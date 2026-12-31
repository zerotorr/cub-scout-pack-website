import json,shutil
from PIL import Image,ImageDraw,ImageFont
D='/workspace/handover-official-resources/scoutbook-howtos/committee/'
font=ImageFont.truetype('/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf',15)
RED=(255,60,0)
def ov(a,b): return not(a[2]<=b[0] or b[2]<=a[0] or a[3]<=b[1] or b[3]<=a[1])
M={'01-nav-permissions-reports-full.png': ('01a-annotated-nav.png', '01-nav.png'), '02-permissions-manager-full.png': ('02a-annotated-permissions-assign.png', '02-permissions-manager.png'), '03-permissions-detail-full.png': ('03a-annotated-permissions-view.png', '03-permissions-detail.png'), '04-reports-hub-full.png': ('04a-annotated-reports-hub.png', '04-reports-hub.png'), '05-advancement-or-po-report-full.png': ('05a-annotated-to-purchase-po.png', '05-to-purchase-po.png'), '06-roster-group-by-dens-full.png': ('06a-annotated-roster-dens.png', '06-roster-dens.png'), '07-add-or-edit-den-full.png': ('07a-annotated-add-den.png', '07-add-den.png'), '08-calendar-full.png': ('08a-annotated-calendar.png', '08-calendar.png'), '09-messaging-full.png': ('09a-annotated-messaging.png', '09-messaging.png'), '10-unit-payment-logs-full.png': ('10a-annotated-payment-logs.png', '10-payment-logs.png')}
for e in json.load(open(D+'v2/hotspots.json'))['shots']:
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
