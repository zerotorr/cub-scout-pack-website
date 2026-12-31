import json,shutil
from PIL import Image,ImageDraw,ImageFont
D='/workspace/handover-official-resources/treasurer-scout-accounts/'
M={'01-nav-full.png':('01a-annotated-nav.png',['01-pack-home-or-nav.png']),'02-unit-payment-logs-full.png':('02a-annotated-list.png',['02-scout-accounts-list.png']),'03-member-payment-logs-full.png':('03a-annotated-member.png',['03-individual-account.png']),'04-record-transaction-type-full.png':('04a-annotated-type-menu.png',['04b-type-dropdown-options.png']),'05-charge-fields-full.png':('04c-annotated-charge.png',['04-charge-dialog.png']),'06-payment-fields-full.png':('05a-annotated-payment.png',['05-payment-dialog.png']),'07-credit-fields-full.png':('06a-annotated-credit.png',['06-credit-or-adjustment-dialog.png']),'08-unit-transactions-tab-full.png':('07a-annotated-unit-tx.png',['07-unit-transactions-tab.png'])}
font=ImageFont.truetype('/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf',15)
RED=(255,60,0)
def ov(a,b): return not(a[2]<=b[0] or b[2]<=a[0] or a[3]<=b[1] or b[3]<=a[1])
for e in json.load(open(D+'v2/hotspots.json')):
    an,raw=M[e['file']]; im=Image.open(D+'v2/'+e['file']).convert('RGB'); W,H=im.size
    [shutil.copy(D+'v2/'+e['file'],D+r) for r in raw]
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
