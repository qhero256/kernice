# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Files broken on purpose in every way that is seen in real life, and what comes back of them. Windows, Linux and macOS."""
import base64
import io
import json
import lzma
import os
import random
import re
import struct
import sys
import tempfile
import time
import unittest
import warnings
import zipfile
import zlib
from pathlib import Path
from xml.etree import ElementTree

HOLD = tempfile.TemporaryDirectory(prefix="kernice-mend-")
TMP = Path(os.path.realpath(HOLD.name))
os.environ.setdefault("KERNICE_STATE", str(TMP / "state"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import core  # noqa: E402
import mend  # noqa: E402

QUIET = core.Ctx(lambda e: None)
# Small files made for this: two photos of the same «camera», a WebP, a GIF, a FLAC and the same video as MP4 and MKV.
SMALL = (
    "{Wp48S^xk9=GL@E0stWa8~^|S5YJf5;8r{$Xk7pTjVS4R9$3)y5{ntFUyY^8_L;@2psf>bODKvSHd|0n5J7B)8O}pCDg>q@wD}@;{P5kHSFJ9S*zPD|)3i~aN`52XD2it;?M=LHNMph@_8@UA@s({PAgWQf|Aqm=+Pr%BWWZS1wkX&lir<mn"
    "9rQgSRCV^@(h|`_oYJf{f6a}#Sk)V?{i;zI0&`a*<#M<p4WJ}kB4KDY^n(Wgk+b7GEK=4x==v7hoR{@6j1ftf>vt^kKAYh0y_tDE|BZ6@54ehb9_c8#5T{hL^}d|&1Xe^QANF5f{dpt`6=}SZZ0PimF7q@y^n*Q^`IoBSaOO*=Cl&=&mJ1)x"
    "YeH)%g%DS^@Oo#N=2-bxEoU|0Nfu;vM1swOJj;trfJ7)+$8d%(pvV#Wd6P)M6U|GH{Zke9GzG2;(P6VBe#)eUp{uEZ86@Ba!rKCGx=sPrGt}}&1W-l67W{@>HSRgP)_(h$a!z?5BpNd%&0xs~;%cCcg}Ar34|ECQFxgJ_$;Yd>Xh4vZN<uXL"
    "uQ%>Om3J52@PPB|n2qDUQ)(edk=AGAuU|itxI{JCBUhDn*gvyhn-Lp~{No;6pC!K3idpf(`>9Q$&;}#e?|ri@Gs6*9R0FNiaM@QDt$@>_=b+s45aj;IyL4dk1tSrEwP5O}r%~S$!Zm)pkD~vwOLa@s<Q5`{*I;V<Hx}I>+o-VkUTR~2KVHk3"
    "#?cR8ww>om-;1vWE0|8JfEY;zESf_?b12TKLW)z35h?=lvQe9$e(jntpTeE)Ib=JBE*vg8RmyO{o)$3Cswf|pn}%BDV_Cj^8ND^Ol>ml@K(EL+z}9b-`jhcOcbQE*aJ9?Y)f|8at?<qB#xJX7Zzb<L`0v>H!vXh;gstVu*op0$C(({3^}Jl2"
    "pU^*+F~qYWw4T=5`VUQ{9sxV##?W?v`^la+71n-WS~m=fEz58wL=!uPaCE6`R$R&UD&DHVyX9wpnF_^VreliRO#=iov2rVhM|Zx}{}lBxhQoW|jcH^w-eE8$+x%$4`LaC|Xpk@&omq;T1WG2_u3(-gO<eCC<=VOa)i_MV1HST=2)le>(0DN3"
    "f+Q_qhL(OJ@})JbUXO(Cjzp_g2uT56imXh)-$ox0rXbjoo`?ti3CrsyeZ#@xpyR7<#Ce`m;lr$h!HJadH5Q?o7E7`yziD*E2*~t%>^8Xl<+JwJAnLbn3!9YggO(_*VxXZT7@5tY9oO?nV#~efpI1lb_aaKMnEe)lpf5o0x}oaQT;WDQv-1cK"
    "9whr4V>y;n4>AgglDgX~?eA)^yMDGJ3m*GJq&G!OhC6@lv*1HhI5qmO!BCT<1C`#K!ui!RZXIB5%!>dP6?>%3(imA!;mO6ZeZk>wXY4R;5K`!^E5#Iy8KE8MgA7gPA=}I`xm2fa29NM^%g{KE5!Iccr0%OFot_WX$h=Xq7h4q+vB)l7nhIRe"
    "(~H$I4@gqf?X%YyVvPlDy1f0obH3P>5OGdj@K`6=E_Z;;J>b+sf-&n9X7iRT1&xTJ%Kz4f9ao!HvUe2IteI-TUJBVZj!S<?QzM$<L$H=}S`V&eq<xzD(&2<>co%w1U}Xp|Qzkvys0UY<xpz!BVoJIXbYTH*(M$rv_uXsXVdl4sw+`VUJrH+y"
    "xp6t!OUCY<aZ%r?`wu7Kfg3qbfM8C_ie~m4pVcM=L04KEc~xquO7EgpN`^lL(nqNep54FaWS+UX&dun*6aJ3n-O4NKA+y5m)AZ)IAHJ|OpVzQMHiX}PxZ8B8L9(`Cifvit(TDvQIMKL|K@b_*P-5ZZTnox>0Pz}_gT=>+GJrHJZX;BW>F%FE"
    "%vX$b3-09g*C~*JJ8Ov<BB3^7Z~fM2x?h8ARiLZ$iC!E=0zqVCmeFjZBEmEm^{$lushS)h?y$A7AUhOYqSG|}W?}g`Ufhw>l*!o_pzXGQJh;WOrgu)g*@<CC)ASxy82&9E#RVntC>>pzYWm7ey_8tsi~;g6gmJjy)1#DJ?BaA~9O3OD9Hl7Q"
    "Z3ai|ll3oS)?@L#4MIf9cEm;KzVhlV7~faPtIx$ODSh|6I@=_JkFXHRgFDhvM5*6^&MW+GnWm@Edc2(^Rl@^0hZZxNNCznBl7_@0OFvwK+{hhus$7P(IcsA<Dkq?Tx`x*)C>ME2ChF1`Ze|Q}JTAxMwv6bC=afI2f+5j~fm*HLQy=pL(gJ!C"
    "LKwM6*>Z)3d7QMmgREYSsPAzC^30ta{1OyKtpNun>Mt-ek>}0iA(-o#dPKcVQb#^IZd`#ctRB@+Eya2Bf4p&&G*J{AwPCF+YNiBmOAG}F=XpT|>tLA!|9<>)_Bt+>MN(F(u`T06T-3h4>)gnPj@96>>%`-_PbvaMPgvE4Mc&o#R(#Z!n>Gv)"
    "pI7uNPuIuL{1B%|bKNLjXD>dxK>KoM%eSel!vN9+zbtjyDD^ADXszMidxrvIxd24Ndtqd=;eX^h@He=SMFqG5MF>I$>{Nnoft<(9<>aopb#8FI?zvdNNkQui?@ljTfo-?Bf7$K7NIOkWIwWZTP?%eG+?>LAO}|%{fJaXr*d;f-I}X6)jGJ|A"
    "6cyltHa|*Mu&hlfkDzIe`LY$f;GcS9L@thvNPAD7-*P8EPHY|;@DA;UUI!E?qL%ft%p&ieA%d84iD5&q$5C%vsF{0k&-azS(>UW04KB40#$rD}N4Kw|mSx?O=G0Z~#w^PQnYssIT%}o#b|v1^twyns<<JVD^P5pI#2tU2adpi5qkY4uO~pSC"
    "?nXgDRyXlviNFtxm*R(u!=w>b>a$J^gDGQ2U6PQi$UeL#xal9Zyw@3k%!)y$yRVBd3&z|l;Wn>JmsP91C+=}zy2<T*q-D*nLlO$HD!Kz1xO@zuSlNDkg<sS3BMzrC-anuS&v>{r&y|a3S2eDmeiUHx4~;%hiG$QJL|$6s`N*Ws@*+v>nH=9_"
    "dH~Q0J{oz`Mis2K%F}i>{W1}4sd(ck*srfl0*=j-`$($0Yc*mO>sN0-ukJwn2{2T@p6qGqhDLfnBhZKR(J^sWIv}mVA{yg)PjGO8R={0oEiQKbhdRl9%c-~=yMbPh1*NwOetG{u!QF7xZ>t}My$}rTeGKv3zf<~lWR=oIPUb-y_{M>P|ITRT"
    "fMUQ&<wg>&9$(pua}Mqlgp_)7?&7j0BXe1u?M&Pz3=PcFRFocR*q4}=Y!G@B;H;yg=B!B(>Vle)&2k_KYM!GLI-abh7ErTxAkFHOCMcwb5*-ZISlqP7KOP?3+t;tx`R%VO|F1~nt4@7G0qa;*6y0WUvW$%|Zlzw^XP+yD>DhPsxa^yQ6*DT4"
    "ldRqaL}*A%-+&FD(PN%<3)v6PI9*`Z4eJKO$;E3ZzjWkh;Wt}f5T=)<XE=lmQYqVz%8$82;OJ{;hZ1WLbl2NrFMndLRzO<+?%Fjv9dgZWh}fwz6wiH^QC-}K*x0{s#9NjWl~lvAS#nWvbX+azrp$KA)oZGO3Qqh;M7$EE%f;NR?A~=`QSY;B"
    "4FRWu#aoXC#BeFyKCr~>sI=|WK<nZq<tcoVF&ubS7(ll|oR{<o%#W$05e0As;r5wpA!(z398!Cx`}!k4f@H4p5NAP<`+F_ew;N5NiV5S#^$$|x5YVE&oG`_bM!Vl~1wtY%)*Pd1eAA9~^#H~vwPJg=8Lm4{$YA8SxS}b%lKPF@9KMR^L!f5+"
    "W%f6)^bhc`U|_S4Ev-d7IGDK?%;ftj>zVw4B?kWil)Mefn?==g;w^$LU_0TVmNrDHA7qyDr)`VX3s%KQ!>L99{8N0ACG&py@GNpggDTs)_~6kKaY)C7Z-pp^f%=4V1M3<IW2rTmH>HjGbSRY0C+DJ5wz~x0;&L5t^XFS5$s1Tswj!t7SHE%?"
    "UC`#|6hvt8Kj5mTKy*i`8)nc`;{~ufgGm3631afqt4^e_iCcy`SBdt)Zdz$d_!RVb>^T0}my+uJXf3?f&3<yYF{MmP7`wWL41L-G?v?ygjVLh@;`)UVr<P@dLIoTwA{s)RhPfZ-C^K9=>JG-7+G1tnPg{OJuWyvspvy9S5I)sFK!?ZiHyBcp"
    "q)X7N1Gj+N2vsL$AozL49yq8$9;oL((-lWT%k6<A*jY`yPI8_mI9eGpmk`A)P>R(QSAQ#Zqdh^a@wYp~$qISZ?Y%UvSclw%+DE*}=$%B{rDdUcz~2JNpYoNS+!IeU(D^lx&>OusFBDobzO9nG<YF(k=#BbQKtBIaUPdV|HL${Jh~HW&tic9T"
    "gE7B7eaO~F?8`XB@S|e%B%QK-R(a9JGXb*cNf9fqy6xp!9$PSet64zI1r*W1QPlDa(}U%l2^Vw1)%Culj24pi^s`Kh@(3Zy37>oxyfScYq8TpOm__&MI1Jc){nB0U@)4u~9w6zh<U;(ANXG;?{r(Q0+xVjOQAcD<Ez22>mB~`CCy^9VCl)Xk"
    "6P@a7y$U{lUC3N!DCuU{7IxW6Pv>&yn$mNgPCw14>!5jcc~MpUpq(p8-k4B1&H@m%bQ!{8HOoP7ekFkN)sNJri_65BiyZ3Aj&h8Mlz*!~bW;b56IYQVO3dQa*Pp^!TZ8_XyCTUVX>8uS4cXbfIi<_@=4*G_*3b$ezB9z(e)W^>#U-Xq$vx*C"
    "8;N-66`!nSEr`tx?ws1$mVS9=_%sd*?JY(f2msd;@g?S=xo=s?^HTq`uuVm1^2C0EdfICoZdY}PS;NV^-qpr9@WlD=Aj_GymfJv(Mt5e%!BBt*MG-t^5GJHapSbW36*4M4rOb6&krCAlBF#!-8ZliQ1<y?6N0ND0266U@vbu)wUmk6_@^CA{"
    "XZf7zqep|7ROtTUH1r+UL{CjSOK;SVQY=cCC_!tWtAWL*2o1rcc)-oO^m)yVEwW0OyD)s>Y}jEE)zFqXB3psnl9!sEG<PaI)k;fB&y|W95xw4Sla0Sb2@lWy4C;6yXu(|~9+0K*LcuMPnlGK3E;^rQBS~!h1{erbRu?WNnS+lN-;RO4vw<Bk"
    "4}BR!uY1sv_X~l9X|+Ntq~yDwu6-+14=F<S+P<O{0Q<?<81YiRU?V?HqE_uJXdXgQ9PcQ|5F{7kQsp8#vT|NYB11E9liTc9-PcZBH-PHrWvizIhlTCb?V+==lY2EVHGBe7(D6S>33t4m0+Y`20=Je}Vnwb!3U|;*7Xe7(kGsWLzZde-i686&"
    "fp6)G+zsHD4M+ON`Z4_yhr%2rCuRCeN3&`p9kJwWL;7I{phcaih=xZ3@uBE_rrsw#5wSIyWnbwGghe3r(K_-)Wj(fl3OQ%t3-69e$JfG5D2WZ%v%ta5t+%~Y_eY7mgS4;?WOK)T>}fHN*uN^^7{WQRc7<xRMo<CD@#YSjHQeR`s6&nexsDzc"
    "ZfAa2_|I{F_N~nz{XK!a#FUUM)yCPJ{a&QxpdMl<8FH2GGE^v`CUBM5g+cMczT!dlaypH$bd9^USbJ7D2D2QI*17Y|LNgbV3Y4O=olu@rF{5iH^807o!ON6-QtIyUh1S9zIP`~BmNX~jl4lxLwRC();?#p0BY0_J7E{jLuo1@|O{uQy?&>qL"
    "4Il&fQdnhMgF@Wc@7Y8LE=Sbnt13|XWj=jp1n5H0@OIk{w1tl<k8o@A<(%75GePP2eUg|I2)i#k-H@`V$Ot-@OwR2zy#H`@&+pp<`;k%o^cFtHtHCtO;{j+q3mWn3aW_>!<Akw!`Sbg>wt8CJ{&6#N{Tx+Dtmp!RBmE%9qf>iwsX`M7IFf@o"
    "U0DKyDPbEQJ|D5<NheIcJ(ybZCWCtpZe~85OOpD@6L1Z@MxZ1wO5}c#pE_`4&yVFn`#EB~KYBLC+_OzvR#1|!wQCmZ(G0pr=BV!AFRN;0#SF}>x$ur{78LcR3VON&;iQU7kuBv(W^%<%@~nD3J5x0e2N~Fx<1<g|k;_2ZTcEL$8J4lSr^67&"
    "ann%}U1*O<m&ntu3WG;t|5G`#Dc(2;bv$)OpbkEJCo_AeJ)Ol9avYty7f>kMDNo>bQjrd)PK4qwY6?LA*L>^XqF_IMZ|)NFyATQb07(#Ah?f0l`He)?7bmyVLct(Kh0$abWv1^8*Kz^2&*nX6zz^PP`MrF#AS+OSlfm9jEq!8Wd)*#-3X4Up"
    "QR>;Xbb@0ToUA^_cG(?PFK!Yp2WZa?2@3nLzo-w&Y`$e&b7Gee4M>zWe^7@DO@evXVeNpb+z4?{nIyqx($_S;^@M{2!oP0#8A~x^{?_Or!`E6@{vY%Qu$6e?QZ9iNh^;M|jBwRLXEK_+(pZ}~-fMLc%Ae7hG4|U^Bo2;{VB!JVkP%)oV7xsQ"
    "bjdhTZc{|&xTpE)qF@;&1Dq+mMMl8!o#WxZ{v@ARHzcQ|Fan6-a4QGvA+n<n6rR3@$SVcdm`TX1TX^j6yDWAHSzzh0VU!0H&?dpuxd0z^gjYD}pCJx0LC?4wcp=1O6Lx0%PwZ=tJgifudN(Xgw{#867~XN}JtN{F&iZKHN&a2NBs0}y_$wH;"
    "IaYJeGbC5gg53#vaoj9@!jLhNrn=Y;<oG_;yUk->NH7+=C=vGTl@m{@Eea-RK_)pZyZ2A$$Weg$eG$AFYdCdmsQ~UX14k%Hm)l+l_~<B>M<#0RaC09=v?FzSh5(S3e24%v3uCf)t7X~9J|$!;O6$mY*HfPmSy=n|xl}#ny~C!sG8(l;knyUX"
    ")dfrRRiS-4_NG-L^YkYpr2%?|#^s5R^_OYgdXDn9;0W_PS>AQ$C<)ki0%2@7dAMObzD0AfuzybWtzG<~8u>T5X;~~N7DNfkw>K(O-4vZ6m)`pO2g`#26@00DgnL@ccZU#6C!7p;gx>j1iDus7UIe*^k<m^t^=0Q3f6}w5R88|)R$1Zk8z3`x"
    "PH)x0+6RcH>%8_eHZl)0e1?(CbXKsJL3~>O?l^w)!21=qUQA^$Jz?SNxtxB%w{{~b{uP=kX*)7icEg*u*Q5_rkb9v0SWdc`a0Wn|&VnWZUP^QsxP7I%Ox6Q&)9`7lJ0|~K_D|&K66Gj}?(?Y5hS%o&*0DTb;)*BSCKig7l}o5(`Ivh?LUEb_"
    "7t?2ccEo*<W%x?_*|vL${ix(e@+OO<yRdb0fDJr(;|{PZC%srtQIxygx@Ga9nO-`FkD!!l>?$9?$jG*qI_E~Jt5%G!p&>QN0S)J}iX3Q_p7fS&EwSI3q?`1B&AJT39yLxU0*tt5t750ZB+Y&kN1&tUL&2sUm5I+@Iq+W5`NJOq-nPg!m)z$1"
    "B7Xq^1|XXIr0AUp6Ei;W5d}7cl+(xXq+;MG1X1<mF9W(C1QGBTl`qK)FYkgeX7!)^%&haFh10Kzt;swLel6162rU*uB=v=i$E#Luveoigvv_Z~<vG){Ke&*YfW9d}l2CAAx3`oYgDimh{1}{GoKj%_u}<9FPLA$N@M3q*=3uw|8qkapsG0-?"
    "-}(%h^&CI*mZ$ZU9bgf8IIw^LE9{3=Dp69EKjlh4-<4X=^-v$jFmtnO>U+^C#b3eM5LGEGPko+AH3&KhpArhUL0jW?SU^m?5$(bt@2qIUh*9FeO`W*b0oPIdY&Y4bk!*1iD3ok{w2or{NtgIJtI4z-UZ%r<hh3JBJ!O4LN)8BS0G06+6mV+c"
    "^P!0;Ki@A<uMu!PY(^X9KDXuPBwH^DaV{p*qx@@>iZXP--Vj3L0n!5Wp(X~u_Ko0*<?LlK$M~~(_rh1^PWfz5lMGVR_wjtHk|^w(If1MfAHr`f!bvdlfBmTdJ$FrpDZ|GRf<&AsluFgD8V)ND1YILPcr7s5;JVmNKSpDf<Glsil7d2BWTkid"
    "ft0<FCV<=?12sM<S03lIE&BuWGysx*@b>=NxA;KBG<><kz}q5n!ZX#kE+Bi%Nd9Hr$tn)qUyx$}cMh4(q&6#V&#{;4VF040xeS$%>^uiV#*&1Rt@8ean~V3Jc-#6BxfXjXvbeq_4@0Ga*EZhttiAofdR{o4Y>aLQ8OrWE3QlFN-Hr)sU>@lU"
    "1%Pnqehw1rCNs)<5?4|VFpEeq1Qm&P3#*BRC<XB6EMbu>-}wtV?_B!lEHCBul+fJNkSH{g%r9R*Y`!bSK1^!U-EL#b7og9e{OlPvb)8LSnKDJiazn_}Mj1NjN;nlw0oXBBVd%0KC8pHhC<h$Xf^L%J)8^DTJ~T&RPJL|R6Li<lY*z^V9k+S{"
    "KWwl1q-!=kB=z)0)E4@DT3fYmE*&M}T{H8>Ns&5^Jx>v5)q$=Bk3}#Lzk8V7A{^}(+&VWmj~8{4n8aVUA{mN0xp1{k*(egCd7rc40!tff_;em(XVZg&4*$OuPMUc)**)t2ylBR*FSTwj1zPm}@jij;B`2tYri{(U_x*%0MiDHySp>8=?e`^}"
    ")T{qx|LDvz;_b&XOxZ$WY9e7FoG#BW7?X4mYpWyhl+wKiP;iKa(eRo;z(Mr8(wK}~5c?l1ua?#PCPoLFPXy<%8k63h)9fKy%3Iw9>_+s}JoD-{$*I%V5X`8YZiSrID%@Aw(Q7QgrG10=H)uHp>8grm3+{)GnZibctovw<li|<>-u7WS?u1}r"
    "9aNe!!@nwR4*)nD*K<jD(l8RD(AYC4pq5hQ3Dq-RcJ5dxq9zMJ6mpT8uVc7jp&6d($^)ZZ-h^pLg{R+W4t{~}{F5LyhLJew%0U=IM<nrF<`hN(nb3hCKb*r#sA51M{x~);r=o}~?$>7yle%!ZHNlYZLoj-)a?84+^IRu`K(a{GktM=3Uj*iV"
    "Z!?b(IThc(>%PJi_^ZL?tZ98m<e-h{bz6r7nt*yUmLIyH$4Hky<Q2f+eh@*|0;nQNevJ^Q&23WKocw1uYk%jYN(RKiA7ilkMXb<E?6#9fjGmG#9#x9T<Itv^9>Q|*T}L!4!Guv9jKv2JmN8tmB1lt`Jnsvh4kw*~2`yWUsjZHX4&7X588wei"
    "?g2I(VjXenY=I~$u#h!~YIS!SoMIM{!!=}xeD_ZpuS<TVnHMsc;~&z$&hdLQ2L&w3*0c{sCWjrc($EFne~oX-=}%(_I)uCHi;hJUIH7zz$C4>+9(J)MOR#e)NoxL@E(E%F3Oy|cbp*+{T>I=4MMOK(HeR3@fRgWsS(Tz=QNVI!&U$LzQ$A5h"
    "x-$GX#nlzXM{1W!&Jix6*!e<?AfK5;8_&1)v&l>6)Mr%<h}zkrLgl$lx2-2QxnZ~<whAXEg2V)A>B458-1y$4t~$dUXP6bIBbUk&q_$lYmaBTJPqqL6k8Xw>7~NTG51zKjGOO03a%QU5p=;W18Iy{KUq6P=0+G1sjarIFkw{1t;wUU4TFrg="
    ">_+>s<(N=wTB2tDY4K=ZPA^fcfNJ7hO7h5^iuT`zgz*NgC-k4m)uPFYkAmL&DU1$UJyAa)c(!Vxgp&j4D31yT*Yb&ez2i5_GYYS}f?f`6q6?~BNM@O-zFl7#lxc!a8AL2;`9FcT>GW2bctfCUPh4oqP}3d0bjIUkEpOxf;7Azx=#eDxli(gQ"
    "+;w7!6plrq$+@K`KDu6FaxA(3R`qUvSy?T&8Jasy@KjGKhE9?u)dzQOR!mg)jHuORItO`58D!EJXMM)v@l9xsJkvwUdimPmXZe%|&0feYHAw=yt}L?l7}mXIviygpJR9Jr$_&0{^;*@6?n2vNNfn{>AOi?{WX~uJ%ryN!{kN1#)R^!Lh)87{"
    "{oZs>^vYMA8E|G0gn*`B@FoHN*^2FFaJM)WTD98>fq&+$jrmdk?DQ#M=!+*u^MC;U7=Z5;OJ0_6Dxc&HvY-GBj@v&gbfj@AOjq?4t;^tO&X2cLGbC6{j&W$qcl8aKoVJpB_%d~7?JOwYW^@)kU7<8EL$VvL5`1iVem=6qC!L?Txlu<dVctdC"
    "OadbLbWnYz;^Izt+KNsDVHj{yW*P<xnm<^Kj$+TW0z>Wpao{-e4po7@o0(e5H@oF>A`6rL0{^s77SxWbcp6!<_w{}9s^<?^L`(m<M@1nVrIgNXJtsB2fWR+{n84njpoi#XvgeI}ocFCNPvAB3Vj3Op65gP2MoYAxeV<)VQ*FKtCb;h77kdO;"
    "Q$~RAECgBPM9XYap(e1>v|c~;gn+xJR@bLUBepNHK1sj#d0)6AUp=L(Y@<ATEL^0uWKL@uH14~Znk;3KKJ3o(^%-Wc(;Uag;KJwf?LpR?9?IHE>A-$OZdNev?OVrMO@yR{t`o_zr3oqcivVd!!1A*NoeiyH64di4z+oRhVISpyrY(DMro%Z9"
    "%t#SV8vT}I6$8%YC;UIG0XouPYVW3Hf#mr<+oLWQR&TDuuW>J&vJl)dL?e@boPTlsUl45w`E4oJgj^kZxpZb!YBd)TeKQ^}%8gutARx_ni=GBIu|4y|gWh0&_W(2|r!-5m%Jw-$R;IbA*n_K(Y!M9I`^<2jH(mZ>u|%ioV>P`*<h{`#?T#eL"
    "!ru2LfS1}F-cBcS{?o1^ddW!zwJL~gyecCDp$s>Tyc;i8Ctz83rzaX`njSt|Jw^#Mq~sK^GbNNGGKsxiF_a>&p=LVCR8pw0=KnM;DgsQz>XmkfAh4$Wc{ob-<V?=fXo&-Ap?bC+LRF01EYG2OM9ksTmbG5^;&e_mo7R@z<?`bL?(2j9FqSw+"
    "!h)aKg?hmYd`)O1F~0#0xlMDLHIPe*xWP0Qeufp$mVXC5eCE;&%$CjqY83AAIK-8rv)DJm5m0c-TarebO|?P0SKkMVg+7djP-vy?>KkrhRe3%jD<=Ex|Ly@gk)Yet-JvrgXf96U_Ch$LI!5+FQO?UXUIH$N5+`?e2OVgHuGQv7CD-!UIS8QG"
    "<|h6=-#(zVqbJH@DkS6v5KKu7)ZtDXIC5`Xv;YGTynFQVFwTH0!hpe_6;nps_blZFl6~%3zIlMRA_%i-5eMMQF4$EVGrQu3GG$J{c#Ga@qzal=-5q}0hcIBz(cEPd{ipQU#N`?)&+?e!XmHe1Jc*C}@U4Yrv~vcgPr?;nWn}L$gcx=p-!$~E"
    "EPrr}TF!I))DdU><*&$HDj`Z0VftiQHbZ5?J5c^Gkbr=g-Ez9RfV_+DS9xz;=o|WmZFm2hv_yX|1r#}f9{d}<4&-t55=#3>$ApSrhQZBDb%-3cH}|1@$r(I>WVsED(5J2V7%C*9g3aSg{=}RQGT=ylIdr|Yi2Xn)W^nRkB6;qmTjHp1eU}&D"
    "NS~+$nvqJ{=Ij>VBfofGMk!jB1RjI{F`IS<f97@F+H2Y4malVC&*qf=oDW_HQ|&ACRZk6z?ZUCsg0igKmU0JHOPAlIPrxZC2LV%9A6BSbSu_5NqNT<WIM}-F@0hw_N-?*}mc%_z>JSfDH$LeYThD5Nl{aG<x35l&kj|Sv+<-MXg90J5&1W78"
    "<$M}}TBVmM#JJ*fu+wZq{G1bYaM4h)B?4N*pre#yFhb^bKB@yF<DRZ-#-VXDG*8O5@;<@<P>->!;NCAo00D$Wy{rKMC{_mWvBYQl0ssI200dcD"
)


def unpack():
    d, out, p = lzma.decompress(base64.b85decode(SMALL)), {}, 0
    while p < len(d):
        n = d[p]
        name, size = d[p + 1:p + 1 + n].decode(), int.from_bytes(d[p + 1 + n:p + 4 + n], "big")
        out[name] = d[p + 4 + n:p + 4 + n + size]
        p += 4 + n + size
    return out


def png(wide=40, high=60):
    chunk = lambda name, d: struct.pack(">I", len(d)) + name + d + struct.pack(">I", zlib.crc32(name + d))      # noqa: E731
    rnd = random.Random(3)
    rows = b"".join(b"\0" + bytes(rnd.randrange(256) for _ in range(wide * 3)) for _ in range(high))
    z = zlib.compress(rows)
    half = len(z) // 2
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", wide, high, 8, 2, 0, 0, 0)) + chunk(b"IDAT", z[:half]) + chunk(b"IDAT", z[half:]) + chunk(b"IEND", b""), rows


def pixels(d):
    """Opens a PNG checking every sum: the bytes of its rows."""
    assert d[:8] == b"\x89PNG\r\n\x1a\n"
    p, z = 8, b""
    while p < len(d):
        n, name = struct.unpack(">I4s", d[p:p + 8])
        body = d[p + 8:p + 8 + n]
        assert struct.unpack(">I", d[p + 8 + n:p + 12 + n])[0] == zlib.crc32(name + body)
        z += body if name == b"IDAT" else b""
        p += 12 + n
    assert name == b"IEND"
    return zlib.decompress(z)


def docx(lines=400):
    word = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    text = "".join(f"<w:p><w:r><w:t>Line {n} of the letter {zlib.crc32(str(n).encode())}</w:t></w:r></w:p>" for n in range(lines))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml", f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{word}"><w:body>{text}</w:body></w:document>')
    return out.getvalue()


def pdf():
    text = b"BT /F1 24 Tf 72 700 Td (Hello there) Tj ET"
    parts = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>", b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
             b"<< /Length %d >>\nstream\n%s\nendstream" % (len(text), text), b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, at = b"%PDF-1.4\n", []
    for n, x in enumerate(parts, 1):
        at.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, x)
    return out + b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % x for x in at) + b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % len(out)


def wav(seconds=1):
    d = b"".join(struct.pack("<h", int(9000 * ((n % 50) / 25 - 1))) for n in range(8000 * seconds))
    return b"RIFF" + struct.pack("<I", 36 + len(d)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 8000, 16000, 2, 16) + b"data" + struct.pack("<I", len(d)) + d


class Mend(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.small = unpack()

    def folder(self):
        return Path(tempfile.mkdtemp(dir=TMP))

    def mend(self, name, data, where=None):
        """Mends a file and gives (its state, the copy, what was saved, its notes), after proving that the original did not change."""
        p = (where or self.folder()) / name
        p.write_bytes(data)
        os.utime(p, (1e9, 1e9))
        row = mend.look_action(QUIET, {"paths": [str(p)]})["rows"][0]
        done = mend.mend_action(QUIET, {"paths": [str(p)]})["rows"][0]
        self.assertEqual(p.read_bytes(), data, "the original is never touched")
        self.assertFalse(list(p.parent.glob("*.part*")))
        notes = {x["k"] for x in row["what"]} | {x["k"] for x in done["notes"]}
        out = Path(done["out"]).read_bytes() if done["out"] else b""
        if done["out"]:
            self.assertNotEqual(done["out"], str(p))
            self.assertEqual(round(os.stat(done["out"]).st_mtime), 1000000000)
            again = mend.look_action(QUIET, {"paths": [done["out"]]})["rows"][0]
            self.assertEqual(again["state"], "ok", (name, again))
        self.assertEqual(bool(out), row["can"], (name, row, done))
        return row["state"], out, done["saved"], notes

    def test_good_files_are_left_alone(self):
        whole = {**self.small, "a.png": png()[0], "a.docx": docx(), "a.pdf": pdf(), "a.wav": wav(), "a.json": b'{"a": [1, 2]}', "a.txt": "Año nuevo".encode(), "a.csv": b"a;b\n1;2\n"}
        for name, d in whole.items():
            state, out, saved, notes = self.mend(name, d)
            self.assertEqual((state, out, saved), ("ok", b"", 100), (name, notes))

    def test_photo_with_rubbish_in_front_and_cut(self):
        d = self.small["1.jpg"]
        state, out, saved, _ = self.mend("a.jpg", b"rubbish" * 9 + d)
        self.assertEqual((state, saved), ("broken", 100))
        self.assertEqual(out, d)
        state, out, saved, notes = self.mend("a.jpg", d[:len(d) * 3 // 4])
        self.assertIn("md.cut", notes)
        self.assertTrue(10 < saved < 100 and out.startswith(b"\xff\xd8") and out.endswith(b"\xff\xd9"))

    def test_photo_without_head_takes_the_one_of_its_sister(self):
        where, d = self.folder(), self.small["1.jpg"]
        pix = d.index(b"\xff\xda")
        self.assertEqual(self.mend("a.jpg", bytes(pix) + d[pix:], where)[0], "hopeless")
        (where / "b.jpg").write_bytes(self.small["2.jpg"])
        state, out, _, notes = self.mend("a.jpg", bytes(pix) + d[pix:], where)
        self.assertEqual(state, "broken")
        self.assertIn("md.fromphoto", notes)
        self.assertEqual(out[out.index(b"\xff\xda"):], d[pix:])

    def test_png(self):
        d, rows = png()
        for bad in (d[:-12], b"\r\n" + d, bytes(8) + d[8:], d[:60] + d[60:].replace(b"IEND", b"IEMD"), d.replace(b"\r\n", b"\n", 1), d[:-16] + b"abcd" + d[-12:]):
            state, out, saved, notes = self.mend("a.png", bad)
            self.assertEqual((state, pixels(out) == rows, saved), ("broken", True, 100), notes)
        state, out, saved, _ = self.mend("a.png", d[:len(d) // 2])
        self.assertEqual(state, "broken")
        got = pixels(out)
        self.assertTrue(len(got) == len(rows) and got[:len(rows) // 3] == rows[:len(rows) // 3] and 30 < saved < 60)

    def test_gif_webp_bmp(self):
        g, w = self.small["g.gif"], self.small["w.webp"]
        self.assertEqual(self.mend("a.gif", b"xx" + g)[1], g)
        self.assertTrue(self.mend("a.gif", g[:len(g) * 2 // 3])[1].endswith(b";"))
        self.assertEqual(self.mend("a.webp", w[:4] + b"\xff\xff\0\0" + w[8:])[1], w)
        head = struct.pack("<2sIHHIIiiHHIIiiII", b"BM", 54 + 4800, 0, 0, 54, 40, 40, 40, 1, 24, 0, 4800, 0, 0, 0, 0)
        b = head + bytes(range(240)) * 20
        self.assertEqual(self.mend("a.bmp", b"\0\0" + b[2:])[1], b)
        self.assertEqual(len(self.mend("a.bmp", b[:3000])[1]), len(b))

    def test_a_size_that_lies_does_not_fill_the_disk(self):
        w = self.small["w.webp"]
        for d in (w[:16] + b"\xf0\xff\xff\x7f" + w[20:], struct.pack("<2sIHHIIiiHHIIiiII", b"BM", 54, 0, 0, 54, 40, 1 << 19, 1 << 19, 1, 32, 0, 0, 0, 0, 0, 0) + bytes(range(100))):
            p = self.folder() / "a.bin"
            p.write_bytes(d)
            row = mend.mend_action(QUIET, {"paths": [str(p)]})["rows"][0]
            self.assertEqual(row["out"], "")
            self.assertEqual([x.name for x in p.parent.iterdir()], ["a.bin"])

    def words(self, d):
        with zipfile.ZipFile(io.BytesIO(d)) as z:
            self.assertIsNone(z.testzip())
            text = z.read("word/document.xml").decode()
        ElementTree.fromstring(text)        # noqa: S314 — made here
        return re.findall("Line \\d+ of the letter \\d+", text)

    def test_word_document(self):
        d = docx()
        all_ = self.words(d)
        end = d.rindex(b"PK\1\2", 0, d.index(b"PK\5\6"))
        for bad in (d[:end], b"x" * 50 + d, d[:d.index(b"PK\1\2")]):
            state, out, _, notes = self.mend("a.docx", bad)
            self.assertEqual((state, self.words(out) == all_), ("broken", True), notes)
        where = d.index(b"word/document.xml") + 17
        size = d.index(b"PK\1\2") - where
        state, out, saved, notes = self.mend("a.docx", d[:where + size // 2] + b"\xff" * 9 + d[where + size // 2 + 9:])
        some = self.words(out)
        self.assertTrue(some == all_[:len(some)] and len(some) > 100 and saved < 100 and "md.text" in notes, (len(some), notes))
        state, out, saved, _ = self.mend("a.docx", d[:where + size * 3 // 4])     # cut in the middle of the text
        self.assertTrue(len(self.words(out)) > 200 and saved < 100)

    def test_plain_zip(self):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for n in range(20):
                z.writestr(f"d/{n}.txt", str(n) * 500)
        d = out.getvalue()
        state, new, saved, notes = self.mend("a.zip", d[:d.index(b"PK\1\2")])
        self.assertIn("md.index", notes)
        with zipfile.ZipFile(io.BytesIO(new)) as z:
            self.assertEqual({n: z.read(n) for n in z.namelist()}, {f"d/{n}.txt": (str(n) * 500).encode() for n in range(20)})

    def test_a_bomb_does_not_fill_the_memory(self):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("word/document.xml", b"<a>" + b" " * (40 << 20))
            z.writestr("[Content_Types].xml", '<!DOCTYPE x [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;">]><Types>&b;</Types>')
        began = time.monotonic()
        p = self.folder() / "a.docx"
        p.write_bytes(out.getvalue()[:-30])
        mend.mend_action(QUIET, {"paths": [str(p)]})
        self.assertLess(time.monotonic() - began, 20)

    def test_pdf(self):
        d = pdf()
        for bad in (b"HTTP/1.1 200 OK\r\n\r\n" + d, d[:d.index(b"xref")], d.replace(b"startxref\n", b"startxref\n9"), d[:d.index(b"trailer")]):
            state, out, _, notes = self.mend("a.pdf", bad)
            self.assertEqual(state, "broken", notes)
            self.assertTrue(out.startswith(b"%PDF-1.") and b"(Hello there) Tj" in out)
            at = int(re.findall(rb"startxref\s+(\d+)", out)[-1])
            self.assertTrue(out[at:at + 4] == b"xref" or re.match(rb"\d+ 0 obj", out[at:at + 20]))
            self.assertRegex(out[at:], rb"/Root 1 0 R")

    def test_sound(self):
        w = wav()
        self.assertEqual(self.mend("a.wav", w[:40] + bytes(4) + w[44:])[1], w)
        cut = self.mend("a.wav", w[:9001])[1]
        self.assertEqual(struct.unpack("<I", cut[4:8])[0], len(cut) - 8)
        self.assertTrue(cut[44:].startswith(w[44:9000]))
        f = self.small["a.flac"]
        self.assertEqual(self.mend("a.flac", b"zz" * 40 + f)[1], f)
        frame = bytes.fromhex("fffb9064") + bytes(413)
        state, out, _, _ = self.mend("a.mp3", b"\1\2\3" * 100 + frame * 40 + b"\5" * 77 + frame * 40)
        self.assertEqual((state, out.count(frame[:4])), ("broken", 80))

    def test_video(self):
        v, k = self.small["v.mp4"], self.small["v.mkv"]
        film = v[v.index(b"mdat") + 4:v.index(b"moov") - 4]
        self.assertGreater(len(film), 500)
        state, out, saved, _ = self.mend("a.mp4", bytes(40) + v)
        self.assertTrue(state == "broken" and film in out and saved == 100)
        where, bad = self.folder(), v[:v.index(b"moov") - 4]                    # the camera ran out of battery: no index
        state, _, _, notes = self.mend("a.mp4", bad, where)
        self.assertEqual(state, "hopeless")
        self.assertIn("md.needvideo", notes)
        (where / "b.mp4").write_bytes(v)
        state, out, saved, notes = self.mend("a.mp4", bad, where)
        self.assertTrue(state == "broken" and b"moov" in out and saved > 90 and "md.model" in notes, (saved, notes))
        state, out, _, notes = self.mend("a.mkv", k[:len(k) * 2 // 3])
        self.assertTrue(state == "broken" and "md.cut" in notes and len(out) > len(k) // 3)
        half = len(k) // 2
        self.assertEqual(self.mend("a.mkv", k[:half] + bytes(90) + k[half + 90:])[0], "broken")

    def test_text(self):
        t = "La cigüeña comió piñón y café, según mamá.\r\n" * 4
        self.assertEqual(self.mend("a.txt", t.encode("cp1252"))[1].decode("utf-8-sig"), t)
        self.assertEqual(self.mend("a.txt", t.encode().decode("cp1252", "replace").encode())[0], "ok" if "\ufffd" in t.encode().decode("cp1252", "replace") else "broken")
        self.assertEqual(self.mend("a.txt", "piñón, camión, jamón".encode().decode("cp1252").encode())[1].decode("utf-8-sig"), "piñón, camión, jamón")
        self.assertEqual(json.loads(self.mend("a.json", b'{"a": [1, 2, {"b": "xyz"}, {"c": "half a wo')[1]), {"a": [1, 2, {"b": "xyz"}, {}]})

    def test_wrong_name_and_nothing_to_do(self):
        where, d = self.folder(), png()[0]
        (where / "a.jpg").write_bytes(d)
        row = mend.mend_action(QUIET, {"paths": [str(where / "a.jpg")]})["rows"][0]
        self.assertTrue(row["out"].endswith(".png") and Path(row["out"]).read_bytes() == d)
        noise = bytes(random.Random(1).randrange(256) for _ in range(30000))
        for name, data in (("e.jpg", b""), ("z.docx", bytes(5000)), ("n.jpg", noise), ("h.zip", b"<!DOCTYPE html><html>404</html>")):
            self.assertEqual(self.mend(name, data)[0], "hopeless", name)
        self.assertEqual(mend.look_action(QUIET, {"paths": [str(where / "no.jpg")]})["rows"][0]["what"][0]["k"], "err.nofile")
        for bad in ({}, {"paths": []}, {"paths": [3]}, {"paths": "x"}, {"paths": ["a\0b"]}):
            self.assertRaises(core.Refused, mend.mend_action, QUIET, bad)

    def test_two_copies_do_not_step_on_each_other(self):
        p = self.folder() / "a.png"
        p.write_bytes(b"xx" + png()[0])
        outs = {mend.mend_action(QUIET, {"paths": [str(p)]})["rows"][0]["out"] for _ in range(3)}
        self.assertEqual(len(outs), 3)

    def test_any_damage(self):
        """A few hundred damages at random: it never fails and never leaves something that does not open."""
        rnd = random.Random(5)
        whole = {**self.small, "a.png": png()[0], "a.docx": docx(60), "a.pdf": pdf(), "a.wav": wav()}
        until, where = time.monotonic() + 2, self.folder()
        ctx = core.Ctx(lambda e: None)
        while time.monotonic() < until:
            name = rnd.choice(sorted(whole))
            d = bytearray(whole[name])
            for _ in range(rnd.choice((1, 1, 3))):
                p, n = rnd.randrange(len(d) + 1), int(10 ** rnd.uniform(0, 3))
                how = rnd.randrange(4)
                if how == 0:
                    del d[p:p + n]
                elif how == 1:
                    d[p:p + n] = bytes(rnd.randrange(256) for _ in range(min(n, len(d) - p)))
                elif how == 2:
                    d[p:p] = bytes(n)
                else:
                    del d[max(20, p):]
            f = where / name
            f.write_bytes(d)
            row = mend.mend_action(ctx, {"paths": [str(f)]})["rows"][0]
            self.assertNotIn("md.failed", {x["k"] for x in row["notes"]}, (name, row))
            self.assertEqual(f.read_bytes(), d)
            if row["out"]:
                os.remove(row["out"])


warnings.simplefilter("ignore", ResourceWarning)
if __name__ == "__main__":
    unittest.main()
