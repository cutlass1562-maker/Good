"""Linux-only fail-closed network isolation for local model inference.
Install before importing third-party ML code. No inherited network sockets allowed.
"""
import ctypes, errno, os, socket

def lock_network():
    if os.name!='posix' or not os.path.isdir('/proc/self/fd'):
        raise RuntimeError('Linux seccomp required')
    for entry in os.listdir('/proc/self/fd'):
        try: target=os.readlink('/proc/self/fd/'+entry)
        except FileNotFoundError: continue
        if target.startswith('socket:'): raise RuntimeError('Inherited socket; refusing inference')
    lib=ctypes.CDLL('libseccomp.so.2')
    lib.seccomp_init.argtypes=[ctypes.c_uint32];lib.seccomp_init.restype=ctypes.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes=[ctypes.c_char_p];lib.seccomp_syscall_resolve_name.restype=ctypes.c_int
    lib.seccomp_rule_add.argtypes=[ctypes.c_void_p,ctypes.c_uint32,ctypes.c_int,ctypes.c_uint]
    lib.seccomp_load.argtypes=[ctypes.c_void_p];lib.seccomp_release.argtypes=[ctypes.c_void_p]
    ctx=lib.seccomp_init(0x7fff0000)
    if not ctx: raise RuntimeError('seccomp init failed')
    try:
        for name in ('socket','socketpair','connect','bind','listen','accept','accept4','sendto','sendmsg','sendmmsg'):
            nr=lib.seccomp_syscall_resolve_name(name.encode())
            if nr<0 or lib.seccomp_rule_add(ctx,0x00050000|errno.EPERM,nr,0)!=0:
                raise RuntimeError('seccomp rule failed: '+name)
        if lib.seccomp_load(ctx)!=0: raise RuntimeError('seccomp load failed')
    finally: lib.seccomp_release(ctx)
    for family in (socket.AF_INET,socket.AF_INET6,socket.AF_UNIX):
        try:
            s=socket.socket(family,socket.SOCK_STREAM)
        except PermissionError: continue
        else:
            s.close();raise RuntimeError('Network isolation failed')
    os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1')
