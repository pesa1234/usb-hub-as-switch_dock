"""Recursive 8051 disassembler. Usage: dis51.py in.bin out.lst [entry extra...]"""
import sys
def build():
    T={}
    def s(o,f,l,k=''): T[o]=(f,l,k)
    s(0,'NOP',1)
    for p in range(8):
        s(0x01|p<<5,'AJMP {a11}',2,'j'); s(0x11|p<<5,'ACALL {a11}',2,'c')
    s(2,'LJMP {a16}',3,'j'); s(0x12,'LCALL {a16}',3,'c')
    s(3,'RR A',1);s(0x13,'RRC A',1);s(0x23,'RL A',1);s(0x33,'RLC A',1)
    s(0x10,'JBC {b},{r3}',3,'b');s(0x20,'JB {b},{r3}',3,'b');s(0x30,'JNB {b},{r3}',3,'b')
    s(0x40,'JC {r2}',2,'b');s(0x50,'JNC {r2}',2,'b');s(0x60,'JZ {r2}',2,'b');s(0x70,'JNZ {r2}',2,'b');s(0x80,'SJMP {r2}',2,'j')
    s(0x22,'RET',1,'e');s(0x32,'RETI',1,'e');s(0x73,'JMP @A+DPTR',1,'e')
    R=[(6,'@R0'),(7,'@R1')]+[(8+i,'R%d'%i) for i in range(8)]
    for h,n in ((0,'INC'),(1,'DEC')):
        s(h<<4|4,n+' A',1);s(h<<4|5,n+' {d1}',2)
        for o,r in R: s(h<<4|o,n+' '+r,1)
    for h,n in ((2,'ADD'),(3,'ADDC'),(4,'ORL'),(5,'ANL'),(6,'XRL'),(9,'SUBB')):
        s(h<<4|4,n+' A,#{i1}',2);s(h<<4|5,n+' A,{d1}',2)
        for o,r in R: s(h<<4|o,n+' A,'+r,1)
    for h,n in ((4,'ORL'),(5,'ANL'),(6,'XRL')):
        s(h<<4|2,n+' {d1},A',2);s(h<<4|3,n+' {d1},#{i2}',3)
    s(0x72,'ORL C,{b}',2);s(0x82,'ANL C,{b}',2);s(0xa0,'ORL C,/{b}',2);s(0xb0,'ANL C,/{b}',2)
    s(0x74,'MOV A,#{i1}',2);s(0x75,'MOV {d1},#{i2}',3)
    for o,r in R:
        s(0x70|o,'MOV '+r+',#{i1}',2);s(0x80|o,'MOV {d1},'+r,2);s(0xa0|o,'MOV '+r+',{d1}',2)
        s(0xb0|o,'CJNE '+r+',#{i1},{r3}',3,'b');s(0xc0|o,'XCH A,'+r,1);s(0xe0|o,'MOV A,'+r,1);s(0xf0|o,'MOV '+r+',A',1)
        if o>=8: s(0xd0|o,'DJNZ '+r+',{r2}',2,'b')
    s(0x83,'MOVC A,@A+PC',1);s(0x93,'MOVC A,@A+DPTR',1);s(0x84,'DIV AB',1);s(0xa4,'MUL AB',1);s(0xa5,'DB 0A5h',1,'e')
    s(0x85,'MOV {d2},{d1}',3);s(0x90,'MOV DPTR,#{a16}',3)
    s(0x92,'MOV {b},C',2);s(0xa2,'MOV C,{b}',2);s(0xa3,'INC DPTR',1)
    s(0xb2,'CPL {b}',2);s(0xb3,'CPL C',1);s(0xb4,'CJNE A,#{i1},{r3}',3,'b');s(0xb5,'CJNE A,{d1},{r3}',3,'b')
    s(0xc0,'PUSH {d1}',2);s(0xd0,'POP {d1}',2);s(0xc2,'CLR {b}',2);s(0xc3,'CLR C',1);s(0xd2,'SETB {b}',2);s(0xd3,'SETB C',1)
    s(0xc4,'SWAP A',1);s(0xc5,'XCH A,{d1}',2);s(0xd4,'DA A',1);s(0xd5,'DJNZ {d1},{r3}',3,'b');s(0xd6,'XCHD A,@R0',1);s(0xd7,'XCHD A,@R1',1)
    s(0xe0,'MOVX A,@DPTR',1);s(0xe2,'MOVX A,@R0',1);s(0xe3,'MOVX A,@R1',1);s(0xf0,'MOVX @DPTR,A',1);s(0xf2,'MOVX @R0,A',1);s(0xf3,'MOVX @R1,A',1)
    s(0xe4,'CLR A',1);s(0xf4,'CPL A',1);s(0xe5,'MOV A,{d1}',2);s(0xf5,'MOV {d1},A',2)
    return T
T=build(); assert len(T)==256,len(T)
SFR={0x81:'SP',0x82:'DPL',0x83:'DPH',0x87:'PCON',0x88:'TCON',0x89:'TMOD',0x8a:'TL0',0x8b:'TL1',0x8c:'TH0',0x8d:'TH1',0xa8:'IE',0xb8:'IP',0xd0:'PSW',0xe0:'ACC',0xf0:'B'}
def dn(x): return SFR.get(x,'%02Xh'%x)
def bn(x): return ('%02Xh.%d'%(0x20+(x>>3),x&7)) if x<0x80 else dn(x&0xf8)+'.%d'%(x&7)
def dec(m,p):
    o=m[p]; f,l,k=T[o]; b=(m[p:p+3]+b'\0\0')[:3]; t=None
    rel=lambda n:(p+n+(b[n-1]-256 if b[n-1]>127 else b[n-1]))&0xffff
    if '{a11}' in f: t=((p+2)&0xf800)|(o>>5)<<8|b[1]
    elif k and '{a16}' in f: t=b[1]<<8|b[2]
    elif '{r2}' in f: t=rel(2)
    elif '{r3}' in f: t=rel(3)
    tx=f.format(a11='%04X'%(t or 0),a16='%04Xh'%(b[1]<<8|b[2]),r2='%04X'%(t or 0),r3='%04X'%(t or 0),b=bn(b[1]),d1=dn(b[1]),d2=dn(b[2]),i1='%02Xh'%b[1],i2='%02Xh'%b[2])
    return tx,l,k,t
def run(m,entries,cases=()):
    code={};calls={};jumps={};st=list(entries)
    while st:
        p=st.pop()
        while p<len(m) and p not in code:
            tx,l,k,t=dec(m,p); code[p]=(tx,l,k,t)
            if k=='c':
                calls.setdefault(t,set()).add(p); st.append(t)
                if t in cases: # Keil switch helper: table after the LCALL
                    q=p+3
                    while True:
                        a=m[q]<<8|m[q+1]
                        if a==0:
                            d=m[q+2]<<8|m[q+3]; jumps.setdefault(d,set()).add(p); st.append(d); break
                        jumps.setdefault(a,set()).add(p); st.append(a); q+=3
                    code[p]=(tx+'   ; switch: '+' '.join('%02X->%04X'%(m[r+2],m[r]<<8|m[r+1]) for r in range(p+3,q,3))+' def->%04X'%(m[q+2]<<8|m[q+3]),l,k,t); break
            elif k in('j','b'): jumps.setdefault(t,set()).add(p); st.append(t)
            if k in('j','e'): break
            p+=l
    return code,calls,jumps
def listing(m,code,calls,jumps):
    out=[];p=0;end=0x4000
    while p<end:
        if p in code:
            if p in calls: out.append('\n; ==== sub_%04X  <- %s'%(p,' '.join('%04X'%x for x in sorted(calls[p])[:14])))
            elif p in jumps: out.append('  L%04X:  ; <- %s'%(p,' '.join('%04X'%x for x in sorted(jumps[p])[:6])))
            tx,l,_,_=code[p]; out.append('%04X  %-9s %s'%(p,m[p:p+l].hex(),tx)); p+=l
        else:
            q=p
            while q<end and q not in code and q-p<16: q+=1
            out.append('%04X  DB %s'%(p,m[p:q].hex(' '))); p=q
    return '\n'.join(out)
if __name__=='__main__':
    m=open(sys.argv[1],'rb').read(); cs=[int(x[2:],16) for x in sys.argv[3:] if x.startswith('s:')]
    en=[0,3,0xb]+[int(x,16) for x in sys.argv[3:] if not x.startswith('s:')]
    c,ca,j=run(m,en,cs); open(sys.argv[2],'w').write(listing(m,c,ca,j))
    print('instructions',len(c),'code bytes',sum(v[1] for v in c.values()),'functions',len(ca))
