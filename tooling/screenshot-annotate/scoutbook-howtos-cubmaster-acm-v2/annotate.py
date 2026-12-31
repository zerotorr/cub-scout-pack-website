import json,shutil
from PIL import Image,ImageDraw,ImageFont
D='/workspace/handover-official-resources/scoutbook-howtos/cubmaster-acm/'
M={'01-calendar-full.png':('01a-annotated-calendar.png','01-calendar-pack.png'),
'02-packwide-invitees-full.png':('02a-annotated-packwide-invite.png','02-new-event-packwide.png'),
'03-record-activities-full.png':('03a-annotated-record-activities.png','03-record-activities.png'),
'04-camping-full.png':('04a-annotated-camping.png','04-camping-or-hiking-entry.png'),
'05-hiking-full.png':('04b-annotated-hiking.png','04b-hiking-entry.png'),
'06-service-full.png':('04c-annotated-service.png','04c-service-hours-entry.png'),
'07-activity-logs-full.png':('04d-annotated-activity-logs.png','04d-activity-logs-list.png'),
'08-new-activity-log-menu-full.png':('04e-annotated-new-log-menu.png','04e-new-activity-log-menu.png'),
'09-swim-personal-info-full.png':('05a-annotated-swim.png','05-swim-if-any.png'),
'10-event-attendance-full.png':('06a-annotated-attendance.png','06-event-attendance.png'),
'11-messaging-full.png':('07a-annotated-messaging.png','07-messaging.png')}
font=ImageFont.truetype('/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf',15)
RED=(255,60,0)
def ov(a,b): return not(a[2]<=b[0] or b[2]<=a[0] or a[3]<=b[1] or b[3]<=a[1])
for e in json.load(open(D+'v2/hotspots.json')):
    an,raw=M[e['file']]; im=Image.open(D+'v2/'+e['file']).convert('RGB'); W,H=im.size
    shutil.copy(D+'v2/'+e['file'],D+raw)
    d=ImageDraw.Draw(im)
    boxes=[(c['x'],c['y'],c['x']+c['w'],c['y']+c['h']) for c in e['callouts']]
    placed=[]
    for i,c in enumerate(e['callouts']):
        b=boxes[i]; txt=f"{i+1}. {c['label']}"
        tw,th=d.textbbox((0,0),txt,font=font)[2:]; pw,ph=tw+16,th+10
        cx,cy=(b[0]+b[2])//2,(b[1]+b[3])//2; g=40
        cands=[(cx-pw//2,b[1]-g-ph),(cx-pw//2,b[3]+g),(b[2]+g,cy-ph//2),(b[0]-g-pw,cy-ph//2),
               (b[2]+g,b[1]-g-ph),(b[0]-g-pw,b[1]-g-ph),(b[2]+g,b[3]+g),(b[0]-g-pw,b[3]+g),
               (b[0]+6,b[1]+6)]
        best=None;bs=1e9
        for k,(x,y) in enumerate(cands):
            x=max(4,min(W-pw-4,x)); y=max(4,min(H-ph-4,y)); r=(x,y,x+pw,y+ph)
            s=k+1000*sum(ov(r,o) for o in placed)+300*sum(ov(r,o) for o in boxes)
            if s<bs: bs,best=s,r
        placed.append(best)
        d.rounded_rectangle((b[0]-3,b[1]-3,b[2]+3,b[3]+3),radius=6,outline=RED,width=4)
        # arrow from pill center toward nearest box point
        px,py=(best[0]+best[2])/2,(best[1]+best[3])/2
        tx=min(max(px,b[0]),b[2]); ty=min(max(py,b[1]),b[3])
        if not ov(best,b) and abs(px-tx)+abs(py-ty)>20:
            sx=min(max(tx,best[0]),best[2]); sy=min(max(ty,best[1]),best[3])
            d.line((sx,sy,tx,ty),fill=RED,width=4)
            import math; a=math.atan2(ty-sy,tx-sx)
            d.polygon([(tx,ty),(tx-14*math.cos(a-0.4),ty-14*math.sin(a-0.4)),(tx-14*math.cos(a+0.4),ty-14*math.sin(a+0.4))],fill=RED)
        d.rounded_rectangle(best,radius=10,fill=(255,236,80),outline=(40,40,40),width=2)
        d.text((best[0]+8,best[1]+4),txt,font=font,fill=(20,20,20))
    im.save(D+an); print(an,im.size)
