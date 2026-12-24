/* Wardrobe regions on the two supplied character sheets. The garment pieces
 * use the same floor origin as their wearer. Extremities pivot at a joint.
 * Coordinates are in the unscaled, 1774 x 887 source pixels. */
module.exports=({cut})=>{
  const lead=125/427, front=125/416, back=125/420;
  const main=[234,434,lead], assistant=[206,871,125/418];
  const star=[1085,426,front], waves=[1512,866,back], walking=[599,433,125/421];

  // Trace the outer scallops and shoulder straps. Each neck ends just under
  // the jaw, keeping the jewel, the bow and the two rows of brass buttons.
  cut('main/bib',1,main,`
    M200 285 Q201 277 198 268 Q194 264 197 257 Q189 253 193 244
    Q195 241 192 239 C191 230 196 225 205 230 L210 232 L219 226
    Q234 224 248 226 L258 232 L265 229 Q276 225 276 236 L274 242
    Q280 253 271 258 Q275 264 269 269 L269 285 Q234 288 200 285Z`);
  cut('prediction/bib',2,[245,426,125/419],`
    M213 283 L212 271 Q208 265 209 258 Q201 252 206 245
    C201 231 209 227 220 236 L232 230 Q244 229 257 230 L269 236
    C278 230 288 228 285 243 L283 245 Q288 253 281 259
    Q282 266 278 270 L277 284 Q245 286 213 283Z`);
  cut('risk/bib',2,[663,426,125/415],`
    M630 283 L629 270 Q625 264 628 258 Q619 254 625 245
    C620 234 624 226 637 236 L650 230 L677 230 L688 236
    C700 228 707 231 702 244 Q706 254 697 259
    Q699 267 696 271 L696 284 Q663 286 630 283Z`);
  cut('advice/bib',2,star,`
    M1053 283 L1051 270 Q1048 264 1051 259 Q1042 255 1047 245
    C1043 232 1048 228 1061 236 L1071 230 L1098 230 L1110 236
    C1121 228 1131 231 1124 244 Q1129 254 1120 259
    Q1122 265 1117 271 L1116 284 Q1085 286 1053 283Z`);
  cut('charts/bib',2,[1510,426,front],`
    M1479 283 L1478 271 Q1474 267 1476 258 Q1467 252 1474 245
    C1469 231 1475 227 1488 236 L1498 230 L1526 230 L1536 236
    C1549 228 1556 230 1551 244 Q1555 253 1547 259
    Q1548 266 1544 271 L1543 284 Q1511 286 1479 283Z`);
  cut('assistant/bib',1,assistant,`
    M188 718 L186 705 Q182 700 185 695 Q180 689 181 683
    Q177 677 173 674 L174 669 Q183 668 192 673 L199 669
    Q222 668 231 663 L235 669 Q249 663 246 680
    Q253 690 246 695 Q249 700 244 705 L241 719 Q214 721 188 718Z`);

  // The waist band belongs to the apron. Removing the center from the skirt
  // prevents a second whale emblem appearing when the apron swings away.
  const apron=`
    M1053 278 Q1085 281 1116 278 L1117 285
    Q1124 285 1124 295 Q1131 301 1128 309 Q1135 317 1126 325
    Q1128 341 1113 340 Q1109 350 1095 347 Q1085 355 1074 349
    Q1060 351 1055 341 Q1040 339 1042 326 Q1033 320 1041 310
    Q1037 301 1046 295 Q1044 286 1053 285Z`;
  cut('skirt',2,star,`
    M1045 290 L1124 290 L1136 302 L1155 320
    Q1173 337 1176 345 L1188 356 Q1189 364 1171 361
    Q1177 371 1162 376 Q1157 385 1146 383 Q1136 390 1127 386
    Q1111 396 1100 390 Q1085 398 1073 391 Q1057 395 1045 387
    Q1032 390 1024 383 Q1012 386 1005 376 Q993 376 990 366
    Q977 358 996 347 Q993 344 1001 335 L1016 318 L1035 299Z`,{holes:[apron]});
  cut('apron',2,star,apron);

  // Sheet 1 has two distinct front cuts. The lead wears a fuller apron and
  // the assistant has a higher left hem, a narrower waist and finer piping.
  const mainApron=`
    M199 280 Q234 282 269 280 L270 287 Q278 289 277 296
    Q286 300 282 310 Q290 321 279 329 Q281 340 264 342
    Q262 349 246 348 Q235 355 224 349 Q211 351 205 342
    Q190 342 190 330 Q180 323 187 311 Q183 300 192 296
    Q191 289 199 287Z`;
  cut('main/skirt',1,main,`
    M180 320 L187 315 L282 315 L291 324 Q295 329 307 326
    Q319 341 326 353 L323 359 Q338 372 330 378
    Q325 383 317 384 Q310 392 295 391 Q287 397 275 393
    Q266 401 250 395 Q235 402 222 396 Q205 400 195 393
    Q182 397 174 392 Q159 394 150 384 Q135 381 132 371
    Q134 366 145 358 Q140 355 142 351 L161 326 Q175 332 180 320Z`,{holes:[mainApron]});
  cut('main/apron',1,main,mainApron);
  const puffApron=`
    M177 715 Q208 714 242 716 L242 723 Q251 725 250 733
    Q259 735 256 745 Q264 755 255 762 Q258 772 243 776
    Q239 784 226 781 Q216 790 204 782 Q190 784 184 776
    Q171 775 170 762 Q161 756 168 744 Q164 735 175 731
    Q171 725 178 724Z`;
  cut('assistant/skirt',1,assistant,`
    M167 729 L247 728 Q279 750 298 780 L294 788
    Q311 802 294 809 Q289 819 276 820 Q264 830 249 826
    Q234 835 219 828 Q197 836 178 825 Q160 830 151 824
    Q141 825 134 818 Q118 816 111 805 Q101 804 95 788
    Q95 782 110 774 Q105 771 109 766 Q128 743 167 729Z`,{holes:[puffApron]});
  cut('assistant/apron',1,assistant,puffApron);

  // The back view has a separate bow and an articulated tail. Both silhouettes
  // are excluded from the skirt. A mirrored underlay can cover the tail gap.
  cut('blouseBack',2,waves,`
    M1479 703 L1477 695 L1476 686 Q1472 683 1475 677
    C1470 665 1475 659 1488 667 L1497 661 L1527 661 L1539 667
    C1550 659 1557 664 1551 676 Q1555 681 1549 687
    L1546 695 L1545 703 Q1536 702 1520 709 L1508 709 Q1488 701 1479 703Z`);
  const backBow=`
    M1473 705 Q1481 698 1507 710 Q1513 707 1521 710
    Q1551 696 1557 705 Q1558 713 1554 734 L1549 741
    L1568 772 L1552 779 L1548 784 L1537 795 L1514 724 L1496 793
    L1481 783 L1462 775 L1481 741 Q1471 738 1473 705Z`;
  cut('skirtBack',2,waves,`
    M1477 715 L1548 715 Q1580 734 1605 768
    Q1592 779 1595 802 L1598 812 Q1571 821 1559 807
    Q1538 753 1516 778 L1538 822 Q1524 833 1501 827
    Q1481 831 1469 825 Q1453 827 1447 820 Q1436 818 1431 812
    Q1420 810 1417 801 L1426 788 L1427 767 Q1439 748 1477 715Z`,{holes:[backBow]});

  // Profile walks left on sheet 1. The sleeve crossing the hip and the red bow
  // behind it are not baked into the skirt, so either arm can pass in front.
  const profileApron=`
    M572 275 Q594 276 615 273 L623 282 L611 283
    Q619 290 612 296 Q620 306 608 310 Q611 321 601 324
    Q597 334 587 334 Q581 341 568 338 Q552 341 544 336
    Q529 334 540 323 L551 307 L560 294 L565 286 L572 283Z`;
  cut('skirtSide',1,walking,`
    M566 295 L614 282 L629 295 L640 306 L650 316 Q658 320 666 317
    L674 310 L700 334 L697 337 Q722 355 692 363
    Q684 370 671 368 Q662 379 650 378 Q637 387 621 383
    Q606 390 591 384 Q573 385 562 379 Q544 379 535 373
    Q523 368 518 356 L530 347 L528 343 L540 330 L551 310Z`,{holes:[profileApron]});
  cut('apronSide',1,walking,profileApron);

  // Right shoe as seen on the sheet. Mirror the shoe, not the whole figure.
  // Pivot is the horizontal center of the sole, at the ground plane.
  cut('shoe',2,[1113.5,426.5,front],`
    M1098 402 L1101 408 Q1113 398 1124 406 L1130 403
    Q1133 424 1121 426 Q1099 430 1097 419 Q1096 412 1098 402Z`);
  cut('shoeBack',2,[1541,866.5,back],`
    M1525 845 Q1540 850 1558 845 C1562 858 1556 867 1543 867
    C1526 868 1520 860 1525 845Z`);
  // The leading shoe points left and is lifted 31 degrees above the floor.
  // Remove that source angle before applying the foot roll from the skeleton.
  cut('shoeSide',1,[540,423,125/421],`
    M521 401 Q522 389 540 392 L546 392 Q552 404 555 407 Q567 414 576 415
    Q572 427 564 433 Q559 435 534 420 Q519 410 521 401Z`);

  // The sleeve starts at the right shoulder. Its cuff and fist share a palm
  // pivot. The sleeve axis is (32,68), about -25 degrees from local down.
  const palmCenter=[300,317,lead];
  cut('sleeve',1,[268,249,lead],`
    M275 242 Q276 250 284 254 Q293 262 294 274
    Q305 284 305 293 L282 303 Q275 297 272 287
    L268 286 Q269 275 270 268 L271 257 Q277 251 275 242Z`);
  cut('cuff',1,palmCenter,`
    M280 301 Q292 291 304 290 Q310 291 308 300
    Q315 305 308 308 Q297 308 285 315 Q279 311 282 307Z`);
  cut('fist',1,palmCenter,`
    M285 313 Q297 307 308 306 C314 310 314 320 307 324
    Q302 330 298 326 Q293 328 291 323Z`);
  // Open hand points up and left, thumb on the viewer's right. Its wrist
  // meets the cuff at (512,569), slightly below the palm pivot.
  cut('palm',1,[506,554,125/417],`
    M492 565 L479 565 C468 565 468 554 477 554 L488 554
    L476 545 C470 541 474 533 481 536 L495 544
    L486 529 C482 521 490 517 496 523 L505 535
    L505 524 C505 515 516 516 517 524 L517 542
    C524 533 536 532 536 540 C533 548 530 546 529 555
    Q528 564 507 573 Q498 574 492 565Z`);

  // Only the two lobes and a short overlap at the stem/fluke joint.
  cut('fluke',2,[1195,364,front],`
    M1187 362 L1190 358 C1179 339 1194 321 1211 308
    Q1217 307 1213 319 Q1221 334 1216 345
    C1230 337 1240 350 1253 338 C1259 337 1251 360 1237 368
    Q1220 378 1204 370 L1193 376Z`);
};
