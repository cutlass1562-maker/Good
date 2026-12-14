import csv, io, zipfile, datetime, pathlib
day = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).date()
root = pathlib.Path("products")
root.mkdir(exist_ok=True)
k = day.toordinal() % 3
title = ["주간 학습 플래너","업무 체크리스트","생활 습관 기록표"][k]
headers = [["날짜","과목","목표","완료","메모"],["날짜","업무","우선순위","마감","완료"],["날짜","습관","목표","실천 여부","메모"]][k]
buf = io.StringIO()
w = csv.writer(buf)
w.writerow(headers)
for i in range(7):
    w.writerow([(day+datetime.timedelta(days=i)).isoformat(),"","","",""])
dest = root / (str(day)+".zip")
if not dest.exists():
    with zipfile.ZipFile(dest,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("template.csv",buf.getvalue().encode("utf-8-sig"))
        z.writestr("사용법.txt",title+"\nCSV를 열고 목표와 진행 상황을 기록하세요.")
        z.writestr("판매초안.txt",title+" — 7일 기록용 양식. 판매 전 검토 필요.")
with zipfile.ZipFile(dest) as z:
    assert z.testzip() is None
print(dest)
