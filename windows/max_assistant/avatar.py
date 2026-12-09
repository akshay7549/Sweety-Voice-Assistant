"""Original vector character, eight gestures and native-audio amplitude lip sync."""
from array import array
import math,time
import tkinter as tk

GESTURES=('wave','nod','shake','think','point','celebrate','shrug','bow')
def pcm_level(pcm):
    a=array('h');a.frombytes(pcm[:len(pcm)//2*2])
    return min(1.0,math.sqrt(sum(x*x for x in a)/max(1,len(a)))/7000)

class Avatar(tk.Canvas):
    def __init__(self,parent,**kwargs):
        super().__init__(parent,width=400,height=320,bg='#0d1422',highlightthickness=0,**kwargs)
        self.expression='calm';self.motion='wave';self.until=time.monotonic()+2
        self.level=0;self.audio_time=0;self.closed=False;self.tick()
        self.bind('<Destroy>',lambda e:setattr(self,'closed',True) if e.widget is self else None)
    def gesture(self,name):
        if name not in GESTURES:raise ValueError('Unknown gesture')
        self.motion=name;self.until=time.monotonic()+2.2
    def audio(self,level):self.level=max(0,min(1,float(level)));self.audio_time=time.monotonic()
    def set_state(self,text):
        text=str(text).lower()
        self.expression='think' if any(x in text for x in ('thinking','understanding','connecting','research')) else 'listen' if any(x in text for x in ('listening','sun raha','connected')) else 'calm'
    def tick(self):
        if self.closed:return
        if self.winfo_viewable():self.draw(time.monotonic())
        self.after(40,self.tick)
    def draw(self,t):
        self.delete('all');realw=max(self.winfo_width(),1);realh=max(self.winfo_height(),1);w=400;h=320
        cx=w/2;cy=h*.42+math.sin(t*2)*3
        active=t<self.until;m=self.motion if active else ''
        if m=='nod':cy+=math.sin(t*11)*8
        if m=='shake':cx+=math.sin(t*12)*10
        if m=='bow':cy+=18
        self.create_oval(cx-110,cy-94,cx+110,cy+125,outline='#244660',width=2)
        self.create_oval(cx-82,cy-82,cx+82,cy+82,fill='#f1c6b6',outline='#17253a',width=3)
        self.create_arc(cx-90,cy-94,cx+90,cy+64,start=0,extent=180,fill='#2e2448',outline='#725578',width=4)
        self.create_oval(cx-92,cy-42,cx-63,cy+42,fill='#2e2448',outline='')
        self.create_oval(cx+63,cy-42,cx+92,cy+42,fill='#2e2448',outline='')
        blink=t%5<.16
        for x in (cx-29,cx+29):
            self.create_line(x-12,cy-15,x+12,cy-18,fill='#33283f',width=3)
            if blink:self.create_line(x-10,cy+1,x+10,cy+1,fill='#33283f',width=3)
            else:
                self.create_oval(x-10,cy-7,x+10,cy+10,fill='white',outline='#66515e')
                self.create_oval(x-4,cy-5,x+4,cy+8,fill='#226b82',outline='')
        self.create_line(cx,cy+10,cx-3,cy+25,cx+3,cy+25,fill='#bc8f83',smooth=True,width=2)
        level=self.level if t-self.audio_time<.18 else 0
        self.create_oval(cx-17,cy+38,cx+17,cy+43+level*24,fill='#963a60',outline='#963a60')
        self.create_polygon(cx-50,cy+82,cx+50,cy+82,cx+80,cy+160,cx-80,cy+160,fill='#446184',outline='#8b9ecb',width=2,smooth=True)
        left=(cx-95,cy+150);right=(cx+95,cy+150)
        if m=='wave':right=(cx+115+math.sin(t*12)*15,cy-5)
        if m=='point':right=(cx+155,cy+58)
        if m=='celebrate':left=(cx-120,cy-20);right=(cx+120,cy-20)
        if m=='shrug':left=(cx-125,cy+72);right=(cx+125,cy+72)
        if m=='think' or self.expression=='think':right=(cx+43,cy+31)
        for start,end in (((cx-48,cy+100),left),((cx+48,cy+100),right)):
            self.create_line(*start,*end,fill='#6685af',width=16,capstyle='round')
            self.create_oval(end[0]-9,end[1]-9,end[0]+9,end[1]+9,fill='#f1c6b6',outline='')
        self.create_text(w/2,h-15,text='SWEETY  ·  '+('speaking' if level>.02 else self.expression),fill='#8cd9ec',font=('Segoe UI',10,'bold'))
        scale=min(realw/400,realh/320)
        self.scale('all',0,0,scale,scale);self.move('all',(realw-400*scale)/2,(realh-320*scale)/2)
