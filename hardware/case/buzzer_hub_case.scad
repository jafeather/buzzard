// Buzzer Hub case: Raspberry Pi 4 only (buttons + lights straight off the GPIO)
// 5x7 cm perfboard for the 74AHCT125 (ring data) and button input protection (1k + 100nF each).
// 5x GX12 2-pin button sockets, labeled H R G B Y left-to-right seen from the back
// (H = host, R/G/B/Y = red/green/blue/yellow player remotes),
// powered through the Pi's own USB-C port (opening in the front wall), 16 mm safe-shutdown button,
// 16-LED WS2812 "winner" ring under a light lens in the lid.
//
//
// battery = true: the battery build. A Waveshare UPS HAT (E) with its 4 x 21700 cells (88 x 56 mm,
// ~56 mm tall) stands in a bay on the left, beside the Pi (not under it); it needs the Buzzard HAT
// (hardware/hat, v0.4+), which takes its 5 V on an XT30 and its I2C on a JST-XH. The case grows to
// fit (wider and taller), the Pi's USB-C opening is closed (charge through the UPS board's USB-C in
// the front wall), the shutdown button moves to the front right, and the lid gets a grille over the
// HAT's fan and vents over the UPS board.
//
// Render one part at a time:  part = "base" | "lid" | "lens" | "fit" | "all"
//   openscad -D 'part="base"' -D battery=true -o case_base_battery.stl buzzer_hub_case.scad
// All dimensions in mm. Measure your parts and adjust the PARAMETERS block.

part = "all";
battery = false;   // true = battery build (see above)
fit_h = 30;      // height of the fit-test print (mm)

/* ---------------- PARAMETERS ---------------- */
wall   = 2.4;     // side wall thickness
floor_t = 2.4;    // floor thickness
// UPS board + cells (battery build). From Waveshare's drawing: board 88 x 56, ports on one long edge:
// USB-C "POWER" 33.4 mm and the ON/OFF slide switch 73.7 mm from the left end (seen from above,
// ports edge up), knob sticking out ~4.8 mm past the edge. Heights are estimates: MEASURE YOURS.
ups_w = 88; ups_d = 56;
ups_board_z = 47;      // top of the UPS board above the case floor (2 layers of 21700 + base plate)
ups_top     = 56;      // tallest part on it (USB-A socket, switch)
ups_x0 = 2.5;          // gap from inner left wall
ups_y0 = 1.5;          // port edge to inner front wall (knob ~0.9 mm proud of the outside)
ups_usbc_x = 88 - 33.4;   // along the case X (board turned ports-to-the-front)
ups_sw_x   = 88 - 73.7;
hat_plug_gap = 20;     // UPS to Pi: room for the HAT's side-entry button plugs + cable bends

in_w   = battery ? ups_x0 + ups_w + hat_plug_gap + 85 + 1.5 : 150;   // inside width  (X)
in_d   = 100;     // inside depth  (Y)
in_h   = battery ? 62 : 45;   // inside height (Z), floor top to lid underside
corner_r = 4;

// Lid
lid_t    = 3;
lip_h    = 4;
lip_t    = 1.6;
lip_gap  = 0.3;

// Lid screw posts (M3 heat-set inserts, then M3x6 button-head screws: longer ones bottom out in the 6 mm hole)
post_d      = 9;
insert_d    = 4.0;   // hole for M3 heat-set insert (check your insert's spec)
insert_depth= 6;
screw_clear = 3.4;

// Raspberry Pi 4 (board 85 x 56, M2.5 holes)
pi_standoff_h = 5;
pi_standoff_d = 6;
pi_screw_hole = 2.2;   // M2.5 self-tapping into plastic
pi_gap_right  = 1.5;   // board end (USB/Ethernet) to inner right wall
pi_gap_front  = 1.0;   // board edge (HDMI/audio) to inner front wall
io_grow_side  = 0.5;   // Ethernet opening: extra width on EACH side (fit test, Dec 2026)
usb_grow_side = 0.75;  // USB openings: extra width on EACH side (2nd fit test: +0.25 more)
io_grow_h     = 0.5;   // USB/Ethernet openings: extra height in total (half at top, half at bottom)

// Driver perfboard (5 x 7 cm protoboard, 2.54 mm pitch, long side front-to-back)
pb_w = 50; pb_d = 70;
pb_hole_inset = 2.0;   // mounting-hole centre from board edge (generic 5x7 boards; measure yours)
pb_hole_d = 2.0;       // self-tap M2
pb_standoff_h = 5;
pb_x0 = 1.0;           // gap from inner left wall
pb_y0 = 12;            // gap from inner front wall
// Safe-shutdown momentary button (front wall, sits above the perfboard parts)
sd_btn_d = 16.2;       // 16 mm panel pushbutton (same type as the buzzer handles)
// classic: front left, above the perfboard. battery: front right, above the Pi's USB/Ethernet stack
// (the UPS fills the front left), clear of the HAT's fan.
sd_btn_x = battery ? in_w - 1.5 - 85 + 73 : 26;   // inner X position
sd_btn_zc = battery ? 35 : 28;   // centre height above floor top (keeps a ~22 mm nut clear of the lid lip)

// Button jacks (back wall)
btn_jack_d = 12.2;     // GX12 (M12 thread). 3.5 mm panel jack = 6.2
jack_zc = 22;          // centre height above floor top
jack_x = [25, 50, 75, 100, 125];   // centres, inner X coords (inner X runs right-to-left seen from the back)
jack_lbl = ["Y", "B", "G", "R", "H"];  // so it reads H R G B Y from the back


// Winner LED ring (generic 16-LED WS2812 5050 ring, ~44.5 OD / ~32 ID) - measure yours
ring_od = 45.1;        // pocket OD (ring OD + clearance)
ring_id = 31.2;        // pocket ID
ring_t  = 3.2;         // pocket depth: PCB + LED height
lens_r  = 24.6;        // lens body radius (fits lid hole)
lens_hole_r = 24.8;    // hole in lid
lens_flange_r = 27.5;
lens_flange_t = 1.2;
lens_skin = 1.0;       // plastic over the LEDs (print lens in white/natural)

$fn = 64;

/* ---------------- DERIVED ---------------- */
out_w = in_w + 2*wall;
out_d = in_d + 2*wall;
base_h = floor_t + in_h;
ft = floor_t;

// Pi board origin (board coords: X along 85, Y along 56, HDMI edge at Y=0)
pi_x0 = wall + in_w - pi_gap_right - 85;
pi_y0 = wall + pi_gap_front;
pi_pcb_top = ft + pi_standoff_h + 1.4;
pi_holes = [[3.5,3.5],[61.5,3.5],[3.5,52.5],[61.5,52.5]];

pb_xa = wall + pb_x0;
pb_ya = wall + pb_y0;

// Lid post positions (avoid Pi ports + perfboard / UPS)
posts = battery ? [
  [wall+ups_x0+ups_w+0.6+post_d/2, wall+5],     // front, against the UPS fence (clear of the HAT's button plugs)
  [wall+5,        wall+ups_y0+ups_d+6.5],        // left wall, just behind the UPS
  [wall+5,        wall+in_d-5],     // back-left
  [wall+in_w-5,   wall+in_d-5],     // back-right
] : [
  [wall+5,        wall+5],          // front-left
  [wall+52.5,     wall+5],          // front-middle, between perfboard and Pi
  [wall+5,        wall+in_d-5],     // back-left
  [wall+in_w-5,   wall+in_d-5],     // back-right
];

// UPS bay (outer coords) and the HAT's fan centre (HAT fan at HAT (29.5, 31) = Pi board (29.5, 25))
ups_xa = wall + ups_x0;
ups_ya = wall + ups_y0;
fan_c = [pi_x0 + 29.5, pi_y0 + 25];

ring_c = [out_w/2, out_d/2];

/* ---------------- HELPERS ---------------- */
module rbox(w, d, h, r) {
  hull() for (x=[r, w-r], y=[r, d-r]) translate([x,y,0]) cylinder(r=r, h=h);
}

module deboss_front(txt, x, z, size=6) {
  translate([x, -0.01, z]) rotate([90,0,0]) mirror([0,0,1])
    linear_extrude(0.81) text(txt, size=size, halign="center", valign="center");
}

module ups_fence() {
  fh = 6; ft2 = 2; c = 0.6;   // height, thickness, clearance round the UPS
  x0 = ups_xa - c; x1 = ups_xa + ups_w + c; y1 = ups_ya + ups_d + c;
  translate([x0-ft2, ups_ya, 0]) cube([ft2, ups_d+c+ft2, ft+fh]);     // left (mostly the wall)
  translate([x1, ups_ya, 0]) cube([ft2, ups_d+c+ft2, ft+fh]);         // right, towards the Pi
  for (x = [x0-ft2, x1-18]) translate([x, y1, 0]) cube([18+ft2, ft2, ft+fh]);   // back corners
}

module deboss_back(txt, x, z, size=6) {
  translate([x, out_d + 0.01, z]) rotate([90,0,0]) mirror([1,0,0])
    linear_extrude(0.81) text(txt, size=size, halign="center", valign="center");
}

/* ---------------- BASE ---------------- */
module base() {
  difference() {
    union() {
      difference() {
        rbox(out_w, out_d, base_h, corner_r);
        translate([wall, wall, ft]) rbox(in_w, in_d, base_h, max(corner_r-wall, 0.5));
      }
      // lid posts
      for (p = posts) translate([p[0], p[1], 0]) cylinder(d=post_d, h=base_h);
      // Pi standoffs
      for (h = pi_holes) translate([pi_x0+h[0], pi_y0+h[1], 0])
        cylinder(d=pi_standoff_d, h=ft+pi_standoff_h);
      // perfboard standoffs
      if (!battery)
        for (sx=[pb_hole_inset, pb_w-pb_hole_inset], sy=[pb_hole_inset, pb_d-pb_hole_inset])
          translate([pb_xa+sx, pb_ya+sy, 0]) cylinder(d=5.5, h=ft+pb_standoff_h);
      // UPS bay: a low fence on the open sides (front = the wall); the lid stops it lifting
      if (battery) ups_fence();
    }

    // heat-set insert holes
    for (p = posts) translate([p[0], p[1], base_h-insert_depth]) cylinder(d=insert_d, h=insert_depth+1);
    // standoff screw holes
    for (h = pi_holes) translate([pi_x0+h[0], pi_y0+h[1], 1]) cylinder(d=pi_screw_hole, h=ft+pi_standoff_h);
    if (!battery)
      for (sx=[pb_hole_inset, pb_w-pb_hole_inset], sy=[pb_hole_inset, pb_d-pb_hole_inset])
        translate([pb_xa+sx, pb_ya+sy, 1]) cylinder(d=pb_hole_d, h=ft+pb_standoff_h);

    // ---- FRONT wall: Pi USB-C power + micro-HDMI x2 (one slot, room for plug overmolds) + audio.
    // Battery build: the Pi's USB-C stays covered (the UPS feeds the Pi through the HAT; two
    // supplies at once would fight), so the slot starts at the first micro-HDMI.
    hdmi_zc = pi_pcb_top + 1.8;
    slot_x0 = battery ? 26 - 7 : 11.2 - 6;
    translate([pi_x0+slot_x0, -1, hdmi_zc-5]) cube([(39.5+8) - slot_x0, wall+2, 10]);

    // ---- FRONT wall (battery): the UPS board's USB-C charge port and its ON/OFF switch
    if (battery) {
      // USB-C: room for the plug's overmold (it has to reach ~1.5 mm in to the socket)
      translate([ups_xa+ups_usbc_x-7, -1, ft+ups_board_z+1.6-4.5]) cube([14, wall+2, 9]);
      // switch knob slot: knob plus its travel, a fingernail or pen moves it
      translate([ups_xa+ups_sw_x-5, -1, ft+ups_board_z+3.5-3]) cube([10, wall+2, 6]);
      deboss_front("CHARGE", ups_xa+ups_usbc_x, ft+ups_board_z-6, 4);
      deboss_front("OFF   ON", ups_xa+ups_sw_x, ft+ups_board_z-6, 4);
    }
    translate([pi_x0+53.5, -1, pi_pcb_top+3]) rotate([-90,0,0]) cylinder(d=8, h=wall+2);

    // ---- RIGHT wall: Pi USB x2 + Ethernet  [centre along the board, width, height]
    // Widened after fit tests: USB by usb_grow_side, Ethernet by io_grow_side (each side); io_grow_h taller, split top/bottom.
    // u = [centre, width, height, extra width per side]
    for (u = [[9,14,17,usb_grow_side], [27,14,17,usb_grow_side], [45.75,16.5,14.5,io_grow_side]])
      translate([wall+in_w-1, pi_y0+u[0]-u[1]/2-u[3], pi_pcb_top-0.5-io_grow_h/2])
        cube([wall+2, u[1]+2*u[3], u[2]+io_grow_h]);

    // ---- FRONT wall: safe-shutdown button
    translate([wall+sd_btn_x, -1, ft+sd_btn_zc]) rotate([-90,0,0]) cylinder(d=sd_btn_d, h=wall+2);

    // ---- BACK wall: 5 button sockets
    for (x = jack_x)
      translate([wall+x, out_d-wall-1, ft+jack_zc]) rotate([-90,0,0]) cylinder(d=btn_jack_d, h=wall+2);

    // labels on back
    for (i = [0:len(jack_x)-1]) deboss_back(jack_lbl[i], wall+jack_x[i], ft+jack_zc+btn_jack_d/2+6);

    // floor vents under the Pi
    for (x = [pi_x0+14 : 6 : pi_x0+56]) translate([x, pi_y0+12, -1]) cube([2.5, 32, ft+2]);

    // rubber-foot recesses (10 mm bumpers)
    for (x=[12, out_w-12], y=[12, out_d-12]) translate([x,y,-0.01]) cylinder(d=10.4, h=0.6);
  }
}

/* ---------------- LID ---------------- */
module lid() {
  difference() {
    union() {
      rbox(out_w, out_d, lid_t, corner_r);
      // locating lip (hangs below the plate, printed upside-down it sits on top)
      translate([0,0,-lip_h]) difference() {
        translate([wall+lip_gap, wall+lip_gap, 0])
          rbox(in_w-2*lip_gap, in_d-2*lip_gap, lip_h, max(corner_r-wall,0.5));
        translate([wall+lip_gap+lip_t, wall+lip_gap+lip_t, -1])
          rbox(in_w-2*lip_gap-2*lip_t, in_d-2*lip_gap-2*lip_t, lip_h+2, 0.5);
        for (p = posts) translate([p[0], p[1], -1]) cylinder(d=post_d+1.5, h=lip_h+2);
      }
    }
    // screw holes + counterbore for M3 button heads
    for (p = posts) {
      translate([p[0], p[1], -lip_h-1]) cylinder(d=screw_clear, h=lid_t+lip_h+2);
      translate([p[0], p[1], lid_t-1.4]) cylinder(d=6.4, h=2);
    }
    // lens hole
    translate([ring_c[0], ring_c[1], -1]) cylinder(r=lens_hole_r, h=lid_t+2);
    // vent slots over the Pi side
    for (x = [out_w-38 : 6 : out_w-14]) translate([x, 18, -1]) cube([2.5, out_d-36, lid_t+2]);
    if (battery) {
      // round grille over the HAT's 30 mm fan, so it pulls in cool air
      intersection() {
        translate([fan_c[0], fan_c[1], -1]) cylinder(r=13, h=lid_t+2);
        for (dx = [-12 : 4 : 12]) translate([fan_c[0]+dx-1, fan_c[1]-14, -2]) cube([2, 28, lid_t+4]);
      }
      // vents over the UPS board's charger and converter (they warm up while charging)
      for (x = [ups_xa+10 : 6 : ups_xa+58]) translate([x, ups_ya+12, -1]) cube([2.5, 32, lid_t+2]);
    }
  }
}

/* ---------------- LENS (print in white / natural PETG or PLA) ---------------- */
module lens() {
  total = lid_t + lens_flange_t;
  difference() {
    union() {
      cylinder(r=lens_r, h=lid_t);
      translate([0,0,lid_t]) cylinder(r=lens_flange_r, h=lens_flange_t);
    }
    // LED ring pocket from below (LEDs face up)
    translate([0,0,-0.01]) difference() {
      cylinder(d=ring_od, h=total-lens_skin);
      translate([0,0,-1]) cylinder(d=ring_id, h=total+2);
    }
  }
}

/* ---------------- CHECKS ---------------- */
if (battery) {
  assert(ups_top < in_h - lip_h - 1, "UPS too tall for the lid: raise in_h");
  assert(norm([fan_c[0]-ring_c[0], fan_c[1]-ring_c[1]]) > lens_flange_r + 14, "fan grille hits the lens");
  echo(str("battery build: outside ", out_w, " x ", out_d, " x ", base_h, " mm (+ lid ", lid_t, ")"));
}

/* ---------------- OUTPUT ---------------- */
if (part == "base") base();
// Quick fit test: the bottom of the base only (floor, standoffs, every port and socket opening).
// Set the Pi on its standoffs and check each port lines up before printing the whole case.
else if (part == "fit") intersection() { base(); translate([-1,-1,-1]) cube([out_w+2, out_d+2, fit_h+1]); }
else if (part == "lid")  translate([0,out_d,lid_t]) rotate([180,0,0]) lid();  // print plate-down (a true flip, NOT a mirror)
else if (part == "lens") translate([0,0,lid_t+lens_flange_t]) mirror([0,0,1]) lens(); // print flange-down
else {
  color("SteelBlue") base();
  color("LightSteelBlue", 0.9) translate([0,0,base_h+25]) lid();
  color("White") translate([ring_c[0], ring_c[1], base_h+25]) lens();
}
