; UGREEN CM418 (Fresco Logic FL7102, firmware 7.99.38.18) -> Switch 2 dock.
; Replaces the Switch 1 dock support already present in the stock firmware.
; The code is written for this chip. The protocol data comes from two MIT-licensed
; projects (see THIRD_PARTY_NOTICES.md):
;  - github.com/mkopec/switch2-hub-patcher, commit 0c6e5e6, in switch2_hub_patcher/:
;    asm/identity_pd3.asm, asm/target_responder.asm, asm/query02.asm,
;    asm/versions.asm, patch_svid.py, and the 15 V / 2.8 A offer of patch_power_15v.py;
;  - github.com/gabireze/baseus-bs-oh102-switch2-dock, commit f37ecdc:
;    firmware/vl103_138_81_2_38/baseus_v7_sf_hpd2.asm, used to compare the command
;    set, and docs/02-root-causes-and-architecture.md for the attach problem.
;
; Rules followed:
;  - no changes to boot code, USB billboard or configuration;
;  - no new RAM: IRAM 36h-38h (already locals of the replaced functions) and
;    the transmit buffer 4000h-4017h;
;  - with non-Nintendo hosts the VDM replies stay the stock ones.
.module cm418_sw2

; --- stock functions called
memset   = 0x0272       ; r7r6=n r5=val r3r2r1=pointer
objcnt   = 0x0c5f       ; a=port -> dptr=&number of objects to send
nmode    = 0x0c6d       ; r7=port -> dptr=&mode (2 = Nintendo)
nmode_a  = 0x0c6e       ; same, a=port
vdmhdr   = 0x0c7e       ; a=port -> dptr=&VDM header, a=value
txcode   = 0x0cc9       ; a=port -> dptr=&code of the message to send
modes1   = 0x0d59       ; DP mode for Nintendo: [4006]=0C [4005]=0
cmdslot  = 0x0db2       ; a=port -> dptr=&"command" byte of the port
nflags   = 0x1036       ; r7=port -> dptr=&flags (bit1 = Nintendo console)
nflags_a = 0x1037       ; same, a=port
prole    = 0x1047       ; a=port -> a=power role (0 = sink, 1 = source)
request  = 0x2f26       ; r7=port r5r4=requests r2r3=delay (r4=80: hard reset)
rxreg    = 0x23e2       ; r5=register, 36h=port -> a
starttmr = 0x32bc       ; r7=port r3=timer r4r5=duration
ignore   = 0x37ae       ; unknown VDM: Not_Supported (35h=port)
setids   = 0x3caa       ; r7=port: selects the mode and the IDs
setstate = 0x3e57       ; r7=port r5=state
txbuf    = 0x4000

.area PATCH (ABS,CODE)

; ---------------------------------------------------------------- accepted SVIDs
.org 0x0751
        ljmp    svidck

; ------------------------------------------------- Discover Identity (hook)
.org 0x0f73
        lcall   ident

; ------------------------------------ 15 V offer: 2.60 A -> 2.80 A (0x0118)
.org 0x18ed
        subb    a,#0x18
.org 0x18f8
        mov     0x4e,#0x18

; ------------------------------------ build replies to 057E0001 commands
; In: r7=port. Header (057E0041) already written by the stock code.
.org 0x20ef
build:
        mov     0x36,r7
        clr     a
        mov     r5,a
        mov     r6,a
        mov     r7,#20
        mov     r3,#1
        mov     r2,#>(txbuf+4)
        mov     r1,#<(txbuf+4)
        lcall   memset
        mov     a,0x36
        lcall   cmdslot
        movx    a,@dptr
        mov     r6,a            ; index into cmds (counts byte)
        mov     dptr,#cmds
        dec     a
        movc    a,@a+dptr
        mov     r5,a            ; command, bit7 = high byte 01
        mov     a,r6
        movc    a,@a+dptr
        anl     a,#0x0f
        mov     r4,a            ; objects in the reply
        inc     r6
        mov     a,r6
        movc    a,@a+dptr
        mov     r6,a            ; offset of the payload in "data"
        mov     dptr,#txbuf+4
        mov     a,r5
        mov     c,acc.7
        clr     acc.7
        movx    @dptr,a
        inc     dptr
        clr     a
        rlc     a
        movx    @dptr,a
        mov     a,0x36
        lcall   objcnt
        mov     a,r4
        movx    @dptr,a
        add     a,#0xfe         ; minus header and command
        jz      b_done
        rl      a
        rl      a
        mov     r4,a
        mov     r3,#8
; copy r4 bytes from data+r6 to 4000h+r3
copy:
        mov     dptr,#data
        mov     a,r6
        movc    a,@a+dptr
        mov     dpl,r3
        mov     dph,#>txbuf
        movx    @dptr,a
        inc     r6
        inc     r3
        djnz    r4,copy
b_done:
        ret

; ---------------------------------------------- full Switch 2 dock identity
; Called in place of setids; r5=r7=port. For other hosts it returns to the stock
; code with r3,r4,r5 intact.
ident:
        lcall   setids
        lcall   nmode
        movx    a,@dptr
        cjne    a,#2,i_gen
        dec     sp              ; skip the rest of the stock function
        dec     sp
        mov     a,r5
        lcall   objcnt
        mov     a,#6
        movx    @dptr,a
        mov     r6,#0
        mov     r4,#20
        mov     r3,#4
        sjmp    copy
i_gen:                          ; generic identity given while the hub is a sink:
        mov     a,r5            ; remember it (flag bit6, unused in stock)
        lcall   prole
        jnz     i_ret
        mov     a,r5
        lcall   nflags_a
        movx    a,@dptr
        orl     a,#0x40
        movx    @dptr,a
i_ret:
        ret

data:                           ; identity: mkopec identity_pd3.asm
        .db     0x7e,0x05,0x60,0x54     ; 0  ID header 5460057E
d_zero:
        .db     0x00,0x00,0x00,0x00     ; 4  Cert Stat
        .db     0x00,0x00,0x62,0x20     ; 8  Product 20620000
        .db     0x31,0x00,0x00,0x65     ; 12 UFP 65000031
        .db     0x00,0x00,0x00,0x00     ; 16
d_01:   .db     0x03,0x05,0x01,0x03     ; 03010503  (target_responder.asm)
d_02:   .db     0x6e,0x00,0x03,0x00     ; 0003006E  (query02.asm)
; replies to 04 and 06: mkopec versions.asm
d_04:   .db     0xda,0x07,0x01,0x33,0x61,0x6d,0x01,0x06
        .db     0xda,0x07,0x01,0x33,0x61,0x6d,0x01,0x06
d_06:   .db     0xda,0x07,0x01,0x33,0x68,0x6d,0x01,0x06
        .db     0xda,0x07,0x01,0x33,0x68,0x6d,0x01,0x06
b_end:

; -------------------------------------------- parse 057E0001 commands
; In: r7=port (also in 35h), Nintendo mode already checked.
.org 0x2333
parse:
        mov     0x36,r7
        mov     r5,#0x3a        ; high bytes of the command: must be zero
        lcall   rxreg
        jnz     p_unk
        mov     r5,#0x3b
        lcall   rxreg
        jnz     p_unk
        mov     r5,#0x39
        lcall   rxreg
        mov     0x37,a
        mov     r5,#0x38
        lcall   rxreg
        jb      acc.7,p_unk
        xch     a,0x37          ; 37h=low byte, a=high byte
        jz      p_low
        cjne    a,#1,p_unk
        orl     0x37,#0x80
p_low:
        mov     r5,#0x33        ; PD header: number of objects received
        lcall   rxreg
        swap    a
        anl     a,#7
        mov     0x38,a
        mov     dptr,#cmds
        mov     r6,#0xfe
        sjmp    p_next
p_unk:
        ljmp    ignore
p_next:
        inc     r6
        inc     r6
        mov     a,r6
        movc    a,@a+dptr
        jz      p_unk
        inc     r6
        cjne    a,0x37,p_next
        mov     a,r6
        movc    a,@a+dptr
        swap    a
        anl     a,#0x0f
        cjne    a,0x38,p_unk
        mov     a,0x36
        lcall   cmdslot
        mov     a,r6
        movx    @dptr,a
        mov     a,0x37
        cjne    a,#0x51,p_ok    ; 51: accepted only with a zero argument
        mov     0x38,#0x3c
p_arg:
        mov     r5,0x38
        lcall   rxreg
        jnz     p_unk
        inc     0x38
        mov     a,0x38
        cjne    a,#0x40,p_arg
p_ok:
        mov     a,0x36
        lcall   vdmhdr
        orl     a,#0x40
        movx    @dptr,a
        mov     r5,#0xd6
        mov     r7,0x36
        lcall   setstate
        mov     a,0x36
        lcall   txcode
        mov     a,#0xd7
        movx    @dptr,a
        clr     a
        mov     r3,a
        mov     r5,#4
        mov     r4,#8
        mov     r7,0x36
        ljmp    starttmr

p_end:

; -------------------------- Discover SVIDs: same order as the official dock (FF01,057E)
.org 0x3162
        mov     dptr,#txbuf+4
        mov     a,#0x7e
        movx    @dptr,a
        inc     dptr
        mov     a,#0x05
        movx    @dptr,a
        inc     dptr
        mov     a,#0x01
        movx    @dptr,a
        inc     dptr
        mov     a,#0xff
        movx    @dptr,a
        sjmp    0x3191

; ------------------- console detection: 15 V request with 2.80 A (0x0118)
.org 0x361c
        cjne    r4,#0x01,t_ret
        cjne    r5,#0x18,t_ret
        ljmp    t_ok
t_ret:
        ret

; Accepted SVIDs: FF00, FF01 and, only in Nintendo mode, 057E.
svidck:
        cjne    r7,#0xff,s_nin
        mov     a,r6
        anl     a,#0xfe
        jz      s_ok
s_no:
        ljmp    0x0760
s_nin:
        cjne    r7,#0x05,s_no
        cjne    r6,#0x7e,s_no
        mov     a,0x35
        lcall   nmode_a
        movx    a,@dptr
        cjne    a,#2,s_no
s_ok:
        mov     0x36,#0x40
        sjmp    s_no
t_end:

; ------------------------------------------------- Discover Modes in Nintendo mode
.org 0x3a1b
        ljmp    modes

.org 0x3f4a
modes:
        lcall   modes1
        mov     dptr,#txbuf+3   ; requested SVID, high byte
        movx    a,@dptr
        cjne    a,#0x05,m_dp
        clr     a               ; 057E: a single mode, all zero
        mov     dptr,#txbuf+6
        movx    @dptr,a
        sjmp    m_set
m_dp:                           ; FF01: 000C0C05, pins C and D in both fields
        mov     dptr,#txbuf+5   ; (stock fills only the "receptacle" field)
        mov     a,#0x0c
        movx    @dptr,a
        mov     a,#0x05
m_set:
        mov     dptr,#txbuf+4
        movx    @dptr,a
        ljmp    0x3a2a

; Console detected. If it already got the generic identity before the power role
; swap (PR_Swap), a delayed hard reset makes it ask again: this is what the stock
; code does at 2A8A, with the same delay. Done only once.
t_ok:
        lcall   nflags
        movx    a,@dptr
        orl     a,#0x02
        mov     c,acc.6
        clr     acc.6
        movx    @dptr,a
        jnc     t_done
        mov     r3,#0x04
        mov     r2,#0x0c
        mov     r5,#0x00
        mov     r4,#0x80
        ljmp    request
t_done:
        ret

; command (bit7 = 01xx), request objects<<4 | reply objects, payload
; command set and lengths: mkopec target_responder.asm
cmds:
        .db     0x20,0x23,d_zero-data
        .db     0x01,0x23,d_01-data
        .db     0x02,0x23,d_02-data
        .db     0x04,0x26,d_04-data
        .db     0x06,0x26,d_06-data
        .db     0x29,0x52,0
        .db     0x44,0x32,0
        .db     0x41,0x32,0
        .db     0x49,0x32,0
        .db     0x23,0x32,0
        .db     0x51,0x32,0
        .db     0xb1,0x32,0             ; 0131
        .db     0
m_end:
