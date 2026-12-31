"""Minimal 8051 emulator (instructions only, no peripherals) used to test the patch."""
class Halt(Exception): pass
class CPU:
    def __init__(s, code):
        s.code=bytes(code[:0x4000]).ljust(0x10000,b'\0'); s.iram=bytearray(256); s.sfr=bytearray(256); s.x={}
        s.pc=0; s.sfr[0x81]=0x52; s.wlog=[]; s.steps=0; s.minsp=255; s.maxsp=0; s.trace=None
        s.xr=lambda a:s.x.get(a,0); s.xw=None; s.cov=set()
    # --- access
    def rd(s,a):
        if a<0x80: return s.iram[a]
        if a==0xd0: # parity
            p=bin(s.sfr[0xe0]).count('1')&1; return (s.sfr[0xd0]&0xfe)|p
        return s.sfr[a]
    def wr(s,a,v):
        if a<0x80: s.iram[a]=v&255
        else: s.sfr[a]=v&255
    @property
    def A(s): return s.sfr[0xe0]
    @A.setter
    def A(s,v): s.sfr[0xe0]=v&255
    @property
    def C(s): return s.sfr[0xd0]>>7
    @C.setter
    def C(s,v): s.sfr[0xd0]=(s.sfr[0xd0]&0x7f)|(0x80 if v else 0)
    @property
    def dptr(s): return s.sfr[0x83]<<8|s.sfr[0x82]
    @dptr.setter
    def dptr(s,v): s.sfr[0x83]=(v>>8)&255; s.sfr[0x82]=v&255
    def ra(s,n): return (s.sfr[0xd0]&0x18)+n
    def R(s,n): return s.iram[s.ra(n)]
    def bit(s,b):
        a=0x20+(b>>3) if b<0x80 else b&0xf8
        return s.rd(a)>>(b&7)&1
    def setb(s,b,v):
        a=0x20+(b>>3) if b<0x80 else b&0xf8
        x=s.rd(a); s.wr(a,(x|1<<(b&7)) if v else (x&~(1<<(b&7))))
    def push(s,v):
        sp=(s.sfr[0x81]+1)&255; s.sfr[0x81]=sp; s.iram[sp]=v&255; s.maxsp=max(s.maxsp,sp)
    def pop(s):
        sp=s.sfr[0x81]; v=s.iram[sp]; s.sfr[0x81]=(sp-1)&255; return v
    def movx_r(s,a): return s.xr(a)&255
    def movx_w(s,a,v):
        s.wlog.append((s.pc0,a,v)); s.x[a]=v
        if s.xw: s.xw(a,v)
    def add(s,v,c):
        a=s.A; r=a+v+c; ac=(a&15)+(v&15)+c>15; ov=((a^r)&(v^r)&0x80)!=0
        s.A=r; p=s.sfr[0xd0]&~0xc4; s.sfr[0xd0]=p|(0x80 if r>255 else 0)|(0x40 if ac else 0)|(4 if ov else 0)
    def subb(s,v):
        a=s.A; c=s.C; r=a-v-c; ac=(a&15)-(v&15)-c<0; ov=((a^v)&(a^r)&0x80)!=0
        s.A=r; p=s.sfr[0xd0]&~0xc4; s.sfr[0xd0]=p|(0x80 if r<0 else 0)|(0x40 if ac else 0)|(4 if ov else 0)
    # --- operand for low nibble 5..15 -> (get,set)
    def opnd(s,lo):
        if lo==5:
            a=s.f(); return (lambda:s.rd(a)),(lambda v:s.wr(a,v))
        a=s.R(lo-6) if lo in(6,7) else s.ra(lo-8)
        return (lambda:s.iram[a]),(lambda v:s.iram.__setitem__(a,v&255))
    def f(s):
        v=s.code[s.pc]; s.pc=(s.pc+1)&0xffff; return v
    def rel(s,cond):
        d=s.f()
        if cond: s.pc=(s.pc+(d-256 if d>127 else d))&0xffff
    def step(s):
        s.pc0=s.pc; s.cov.add(s.pc); s.steps+=1
        if s.trace: s.trace(s)
        o=s.f(); hi,lo=o>>4,o&15
        if lo==1:
            t=((o>>5)<<8)|s.f(); 
            if o&0x10: s.push(s.pc&255); s.push(s.pc>>8)
            s.pc=(s.pc&0xf800)|t; return
        if o==0: return
        if o in(0x02,0x12):
            h=s.f(); l=s.f()
            if o==0x12: s.push(s.pc&255); s.push(s.pc>>8)
            s.pc=h<<8|l; return
        if o in(0x22,0x32): h=s.pop(); l=s.pop(); s.pc=h<<8|l; return
        if o==0x03: s.A=(s.A>>1)|(s.A&1)<<7; return
        if o==0x13: a=s.A; s.A=(a>>1)|s.C<<7; s.C=a&1; return
        if o==0x23: s.A=(s.A<<1)|(s.A>>7); return
        if o==0x33: a=s.A; s.A=(a<<1)|s.C; s.C=a>>7; return
        if o in(0x10,0x20,0x30):
            b=s.f(); v=s.bit(b)
            if o==0x10 and v: s.setb(b,0)
            s.rel(v if o!=0x30 else not v); return
        if o==0x40: s.rel(s.C); return
        if o==0x50: s.rel(not s.C); return
        if o==0x60: s.rel(s.A==0); return
        if o==0x70: s.rel(s.A!=0); return
        if o==0x80: s.rel(True); return
        if o==0x73: s.pc=(s.dptr+s.A)&0xffff; return
        if o==0x90: h=s.f(); s.dptr=h<<8|s.f(); return
        if o==0xa3: s.dptr=(s.dptr+1)&0xffff; return
        if o==0x83: s.A=s.code[(s.pc+s.A)&0xffff]; return
        if o==0x93: s.A=s.code[(s.dptr+s.A)&0xffff]; return
        if o==0x84:
            b=s.sfr[0xf0]; s.C=0
            if b: s.A,s.sfr[0xf0]=s.A//b,s.A%b; s.sfr[0xd0]&=~4
            else: s.sfr[0xd0]|=4
            return
        if o==0xa4:
            r=s.A*s.sfr[0xf0]; s.A=r; s.sfr[0xf0]=r>>8; s.C=0; s.sfr[0xd0]=(s.sfr[0xd0]&~4)|(4 if r>255 else 0); return
        if o==0xe0: s.A=s.movx_r(s.dptr); return
        if o in(0xe2,0xe3): s.A=s.movx_r(s.rd(0xa0)<<8|s.R(o&1)); return
        if o==0xf0: s.movx_w(s.dptr,s.A); return
        if o in(0xf2,0xf3): s.movx_w(s.rd(0xa0)<<8|s.R(o&1),s.A); return
        if o==0xe4: s.A=0; return
        if o==0xf4: s.A=~s.A; return
        if o==0xc4: s.A=(s.A>>4)|(s.A<<4); return
        if o==0xc0: s.push(s.rd(s.f())); return
        if o==0xd0: a=s.f(); s.wr(a,s.pop()); return
        if o==0xc3: s.C=0; return
        if o==0xd3: s.C=1; return
        if o==0xb3: s.C=not s.C; return
        if o==0xc2: s.setb(s.f(),0); return
        if o==0xd2: s.setb(s.f(),1); return
        if o==0xb2: b=s.f(); s.setb(b,not s.bit(b)); return
        if o==0x92: s.setb(s.f(),s.C); return
        if o==0xa2: s.C=s.bit(s.f()); return
        if o==0x72: s.C=s.C|s.bit(s.f()); return
        if o==0x82: s.C=s.C&s.bit(s.f()); return
        if o==0xa0: s.C=s.C|(1-s.bit(s.f())); return
        if o==0xb0: s.C=s.C&(1-s.bit(s.f())); return
        if o==0xc5: a=s.f(); v=s.rd(a); s.wr(a,s.A); s.A=v; return
        if o==0xd4: raise Halt('DA not supported')
        if o==0xd5: a=s.f(); v=(s.rd(a)-1)&255; s.wr(a,v); s.rel(v); return
        if o==0x04: s.A=s.A+1; return
        if o==0x14: s.A=s.A-1; return
        if hi in(0,1) and lo>=5: g,w=s.opnd(lo); w(g()+(1 if hi==0 else -1)); return
        if hi in(4,5,6) and lo in(2,3):
            a=s.f(); v=s.A if lo==2 else s.f(); x=s.rd(a); s.wr(a,x|v if hi==4 else x&v if hi==5 else x^v); return
        if hi in(2,3,4,5,6,9) and lo>=4:
            v=s.f() if lo==4 else s.opnd(lo)[0]()
            if hi==2: s.add(v,0)
            elif hi==3: s.add(v,s.C)
            elif hi==4: s.A=s.A|v
            elif hi==5: s.A=s.A&v
            elif hi==6: s.A=s.A^v
            else: s.subb(v)
            return
        if hi==7 and lo>=4:
            if lo==4: s.A=s.f()
            else: g,w=s.opnd(lo); w(s.f())
            return
        if hi==8 and lo>=5:
            g,_=s.opnd(lo); v=g(); s.wr(s.f(),v); return
        if hi==0xa and lo>=6: _,w=s.opnd(lo); w(s.rd(s.f())); return
        if hi==0xb and lo>=4:
            if lo==4: a=s.A; v=s.f()
            elif lo==5: a=s.A; v=s.rd(s.f())
            else: a=s.opnd(lo)[0](); v=s.f()
            s.C=a<v; s.rel(a!=v); return
        if hi==0xc and lo>=6: g,w=s.opnd(lo); v=g(); w(s.A); s.A=v; return
        if hi==0xd and lo>=8: g,w=s.opnd(lo); v=(g()-1)&255; w(v); s.rel(v); return
        if hi==0xe and lo>=5: s.A=s.opnd(lo)[0](); return
        if hi==0xf and lo>=5: _,w=s.opnd(lo); w(s.A); return
        raise Halt('opcode %02x at %04x'%(o,s.pc0))
    def call(s,addr,limit=200000,**regs):
        """Call a function and return when its final RET executes."""
        sp=s.sfr[0x81]; s.push(0xf0); s.push(0xff)  # return address 0xFFF0
        for k,v in regs.items(): s.iram[s.ra(int(k[1]))]=v
        s.pc=addr; n=0
        while s.pc!=0xfff0:
            s.step(); n+=1
            if n>limit: raise Halt('too many steps, pc=%04x'%s.pc)
        if s.sfr[0x81]!=sp: raise Halt('unbalanced stack')
        return s.iram[s.ra(7)]
