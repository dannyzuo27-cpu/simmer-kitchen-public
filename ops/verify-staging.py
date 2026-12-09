#!/usr/bin/env python3
"""Exercise a staging-only SSH-forwarded loopback endpoint using test identity."""
import urllib.request,urllib.error,json,pathlib,datetime,base64,io,time,uuid
BASE='http://127.0.0.1:18787';REPORT=[];FIXTURE='acceptance-'+uuid.uuid4().hex
def request(route,method='GET',body=None,auth=True):
 headers={'x-clawchat-user-id':'stage-acceptance-test'} if auth else {}
 if body is not None:headers['content-type']='application/json'
 req=urllib.request.Request(BASE+route,data=None if body is None else json.dumps(body).encode(),headers=headers,method=method)
 try:
  with urllib.request.urlopen(req,timeout=110) as r:status=r.status;raw=r.read()
 except urllib.error.HTTPError as e:status=e.code;raw=e.read()
 try:data=json.loads(raw)
 except:data={'non_json_bytes':len(raw)}
 return status,data
for route,auth,expected in [('/api/health',False,200),('/',False,401)]:
 status,data=request(route,auth=auth);assert status==expected;(REPORT.append({'check':route+' anonymous','status':status,'data':data}))
status,initial=request('/api/bootstrap');assert status==200 and len(initial['recipes'])==12
REPORT.append({'check':'pre-test bootstrap','recipes':len(initial['recipes']),'fridge':len(initial['fridge'])})
status,data=request('/api/fridge/scan-receipt','POST',{'items':[{'id':FIXTURE,'canonical_key':'chicken','name':{'zh':'测试鸡肉','en':'Test chicken'},'level':4,'days':2,'unit_price':12.34}]});assert status==200;REPORT.append({'check':'simulated receipt inventory','status':status})
status,data=request('/api/cook/sos','POST',{'recipe_id':'r1','step_index':0,'problem':'太咸了'});assert status==200 and data['advice'] and data['current_step'];REPORT.append({'check':'SOS with real recipe/step','status':status,'data':data})
status,data=request('/api/cook/finish','POST',{'recipe_id':'r1','deductions':[{'id':FIXTURE,'levels':1}]});assert status==200
item=next(x for x in data['fridge'] if x['id']==FIXTURE);assert item['level']==3 and len(data['polaroids'])>=1
REPORT.append({'check':'atomic finish stock and meal log','status':status,'level':item['level'],'meal_logs':len(data['polaroids'])})
# Truthful probe: the configured platform model must OCR; a dependency failure is recorded, never fabricated.
try:
 from PIL import Image,ImageDraw
 image=Image.new('RGB',(600,360),'white');ImageDraw.Draw(image).text((35,35),'TEST RECEIPT\nChicken 600g 12.34\nTOTAL 12.34',fill='black');buffer=io.BytesIO();image.save(buffer,format='PNG')
 status,data=request('/api/fridge/scan-receipt','POST',{'data_url':'data:image/png;base64,'+base64.b64encode(buffer.getvalue()).decode()})
 REPORT.append({'check':'actual image OCR platform probe','status':status,'data':data,'passed':status==200})
except Exception as e:REPORT.append({'check':'actual image OCR platform probe','passed':False,'error':str(e)})
status,data=request('/api/recipes/import','POST',{'url':'https://www.bbcgoodfood.com/recipes/easy-pancakes'});REPORT.append({'check':'recipe import including household adaptation','status':status,'data':data,'passed':status==200 and data.get('ok') is True})
result={'observed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'checks':REPORT,'liveware_registered':False,'market_submitted':False}
pathlib.Path('ops/evidence/stage-4-third-api.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(result,ensure_ascii=False))
