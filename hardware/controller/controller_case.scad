// Buzzard host controller: a hand-held box with four 16 mm panel pushbuttons (the same type as the
// buzzer handles and the hub's shutdown button) in a 2x2 grid,
//   A (red)   B (blue)
//   C (green) D (yellow)
// wired to the hub's host socket by a 5-core cable with a GX12-5 plug on the hub end
// (pins 1-4 = A-D, pin 5 = GND; see docs/plans/host-controller.md).
//
// Two prints: the shell (top panel + walls, printed top face DOWN) and a flat bottom plate that
// screws on with 4 x M3 into heat-set inserts in the corner posts.
//
// Render one part at a time:  part = "shell" | "bottom" | "all" | "exploded"
//   openscad -D 'part="shell"'  -o controller_shell.stl  controller_case.scad
//   openscad -D 'part="bottom"' -o controller_bottom.stl controller_case.scad
// All dimensions in mm. Measure your parts and adjust the PARAMETERS block.

part = "all";

/* ---------------- PARAMETERS ---------------- */
// Buttons. btn_size = 16: 16 mm screw-nut momentary pushbuttons (default; 16.2 mm hole, ~20 mm
// behind the panel with the wires on). btn_size = 30: 30 mm snap-in arcade buttons (Sanwa OBSF-30).
btn_size   = 16;
btn_hole   = btn_size == 16 ? 16.2 : 30.2;   // panel hole
btn_bezel  = btn_size == 16 ? 22   : 34;     // cap/bezel above the panel: sets the spacing (measure yours)
btn_nut    = btn_size == 16 ? 24   : 0;      // nut across corners under the panel (0 = snap-in)
btn_pitch  = btn_size == 16 ? 32   : 46;     // centre-to-centre, both ways
btn_depth  = btn_size == 16 ? 20   : 36;     // body + switch + terminals below the panel

top_t      = 3;      // top panel (16 mm: the nut's thread takes it easily; 30 mm snap-in: 2-3.9 mm)
wall       = 2.6;
in_h       = btn_size == 16 ? 30 : 40;   // inside height, under the top panel to the bottom plate's top
corner_r   = 6;      // vertical corners ("slight radius")
edge_r     = 1.5;    // rounded top edge

// Outside footprint: the 2x2 grid plus margin round the bezels for the letters and the posts
out_w      = btn_size == 16 ? 76 : 110;
out_d      = out_w;

// Bottom plate
bot_t      = 3;
lip_h      = 3;      // locating lip that drops inside the walls
lip_t      = 1.6;
lip_gap    = 0.3;

// Corner posts: M3 heat-set inserts (same as the hub case), M3 x 8 button-head screws
post_d       = 9;
post_inset   = 8.5;  // post centre from the outside edges
insert_d     = 4.0;
insert_depth = 6;
screw_clear  = 3.4;
cbore_d      = 6.4;  // counterbore for the button head
cbore_h      = 1.6;

// Cable: through the back wall, held by a zip tie through an anchor on the bottom plate
cable_d      = 6.0;  // 5-6 mm alarm cable / Cat5e
cable_z      = 7;    // hole centre above the bottom plate's top (the cable lies over the tie anchor)
tie_w        = 4;    // zip-tie slot width
// Alternative: a GX12-5 socket in the back wall instead of a fixed cable (then a plug-to-plug lead)
gx12_socket  = false;
gx12_hole    = 12.2;

// Letters next to each button (debossed in the top)
letters      = ["A", "B", "C", "D"];
letter_size  = btn_size == 16 ? 6 : 7;
letter_depth = 0.8;

// Feet: 10 mm self-adhesive rubber bumpers
foot_d   = 10.4;
foot_rec = 0.6;

$fn = 64;

/* ---------------- DERIVED ---------------- */
cx = out_w / 2;
cy = out_d / 2;
shell_h = top_t + in_h;                       // the shell's height (the plate closes the bottom)
// button centres, A B on the far row (back, +Y, where the cable leaves), C D near the player
btns = [[cx - btn_pitch/2, cy + btn_pitch/2], [cx + btn_pitch/2, cy + btn_pitch/2],
        [cx - btn_pitch/2, cy - btn_pitch/2], [cx + btn_pitch/2, cy - btn_pitch/2]];
posts = [[post_inset, post_inset], [out_w - post_inset, post_inset],
         [post_inset, out_d - post_inset], [out_w - post_inset, out_d - post_inset]];
// letters sit on the diagonal outside each button, towards the box corner
letter_k = (btn_bezel/2 + 2 + letter_size/2) / sqrt(2);
function letter_pos(i) = let(b = btns[i]) b + letter_k * [sign(b[0] - cx), sign(b[1] - cy)];

assert(btn_pitch >= btn_bezel + 6, "buttons too close");
assert(btn_depth <= in_h - 2, "inside height too low for the buttons");
assert(out_w/2 - btn_pitch/2 - btn_bezel/2 >= letter_size, "no room for the letters");
// the nut (or snap-in body) must clear the corner posts
assert(norm(btns[2] - posts[0]) >= max(btn_nut, 24)/2 + post_d/2 + 1, "buttons hit the corner posts");

/* ---------------- HELPERS ---------------- */
module rbox(w, d, h, r) {
  hull() for (x=[r, w-r], y=[r, d-r]) translate([x,y,0]) cylinder(r=r, h=h);
}
// box with rounded vertical corners and a rounded top edge
module rbox_top(w, d, h, r, er) {
  hull() {
    rbox(w, d, h - er, r);
    for (x=[r, w-r], y=[r, d-r]) translate([x, y, h - er])
      rotate_extrude() translate([r - er, 0]) circle(r=er);
  }
}

/* ---------------- SHELL ---------------- */
// Modelled upright (top panel up); print it upside down.
module shell() {
  difference() {
    union() {
      difference() {
        rbox_top(out_w, out_d, shell_h, corner_r, edge_r);
        translate([wall, wall, -0.01]) rbox(out_w - 2*wall, out_d - 2*wall, in_h + 0.01, corner_r - wall);
      }
      // corner posts, from the top panel down to the plate
      for (p = posts) translate([p[0], p[1], 0]) cylinder(d=post_d, h=shell_h - 0.01);
      // posts blend into the corner walls
      for (p = posts) hull() {
        translate([p[0], p[1], 0]) cylinder(d=post_d, h=shell_h - 0.01);
        translate([p[0] < cx ? wall/2 + 2 : out_w - wall/2 - 2, p[1] < cy ? wall/2 + 2 : out_d - wall/2 - 2, 0])
          cylinder(d=1, h=shell_h - 0.01);
      }
    }
    // button holes
    for (b = btns) translate([b[0], b[1], in_h - 1]) cylinder(d=btn_hole, h=top_t + 2);
    // letters
    for (i = [0:3]) let(p = letter_pos(i))
      translate([p[0], p[1], shell_h - letter_depth]) linear_extrude(letter_depth + 1)
        text(letters[i], size=letter_size, font="Liberation Sans:style=Bold", halign="center", valign="center");
    // insert holes
    for (p = posts) translate([p[0], p[1], -0.01]) cylinder(d=insert_d, h=insert_depth + 0.01);
    // cable / socket hole in the back wall (+Y), centred
    if (gx12_socket)
      translate([cx, out_d - wall - 1, cable_z + 4]) rotate([-90,0,0]) cylinder(d=gx12_hole, h=wall + 2);
    else
      translate([cx, out_d - wall - 1, cable_z]) rotate([-90,0,0]) cylinder(d=cable_d, h=wall + 2);
  }
}

// A zip-tie anchor on the bottom plate just inside the cable hole: thread a tie through its
// tunnel and round the cable, so a tug on the cable pulls on the tie, not on the switch wires.
tie_y = out_d - wall - 12;                       // anchor centre, 12 mm in from the back wall
module tie_anchor() {
  aw = 12; ad = 7; ah = 5;                       // across, front-to-back, height
  translate([cx - aw/2, tie_y - ad/2, 0]) difference() {
    cube([aw, ad, ah]);
    translate([-1, (ad - tie_w)/2, 1.2]) cube([aw + 2, tie_w, 1.8]);   // tunnel for a 3.6 mm tie
  }
}

/* ---------------- BOTTOM PLATE ---------------- */
module bottom() {
  difference() {
    union() {
      rbox(out_w, out_d, bot_t, corner_r);
      // locating lip inside the walls, notched round the posts and the cable bridge
      translate([0, 0, bot_t]) difference() {
        translate([wall + lip_gap, wall + lip_gap, 0])
          rbox(out_w - 2*(wall + lip_gap), out_d - 2*(wall + lip_gap), lip_h, corner_r - wall);
        translate([wall + lip_gap + lip_t, wall + lip_gap + lip_t, -0.01])
          rbox(out_w - 2*(wall + lip_gap + lip_t), out_d - 2*(wall + lip_gap + lip_t), lip_h + 0.02, corner_r - wall - lip_t);
        for (p = posts) translate([p[0], p[1], -0.01]) cylinder(d=post_d + 1, h=lip_h + 0.02);
        // room for the cable where it comes through the back wall
        translate([cx - cable_d, out_d - wall - lip_t - 2, -0.01]) cube([2*cable_d, lip_t + 3, lip_h + 0.02]);
      }
      if (!gx12_socket) translate([0, 0, bot_t]) tie_anchor();
    }
    // screw holes + counterbores (from underneath)
    for (p = posts) translate([p[0], p[1], -0.01]) {
      cylinder(d=screw_clear, h=bot_t + 1);
      cylinder(d=cbore_d, h=cbore_h);
    }
    // feet recesses
    for (p = posts) translate([p[0] + (p[0] < cx ? 9 : -9), p[1] + (p[1] < cy ? 9 : -9), -0.01])
      cylinder(d=foot_d, h=foot_rec + 0.01);
    // label underneath (mirrored so it reads from below)
    translate([cx, cy, -0.01]) mirror([1,0,0]) linear_extrude(0.6)
      text("BUZZARD", size=8, font="Liberation Sans:style=Bold", halign="center", valign="center");
  }
}

/* ---------------- PREVIEW HELPERS ---------------- */
colors = ["#d32f2f", "#1976d2", "#388e3c", "#fbc02d"];
module button_dummy(i) {
  b = btns[i];
  translate([b[0], b[1], shell_h]) {
    color(colors[i]) { cylinder(d=btn_bezel, h=3); translate([0,0,3]) cylinder(d=btn_bezel*0.72, h=4); }
    color("#555") translate([0,0,-top_t - btn_depth]) cylinder(d=btn_hole - 0.4, h=btn_depth);
    if (btn_nut > 0) color("#999") translate([0,0,-top_t - 4]) cylinder(d=btn_nut, h=4, $fn=6);
  }
}

if (part == "shell") rotate([180,0,0]) translate([0, -out_d, -shell_h]) shell();   // print orientation
else if (part == "bottom") bottom();
else if (part == "exploded") {
  color("#3a3a3a") translate([0, 0, bot_t + 25]) shell();
  color("#666") bottom();
  translate([0, 0, bot_t + 25]) for (i=[0:3]) button_dummy(i);
} else {
  color("#3a3a3a") translate([0, 0, bot_t]) shell();
  color("#666") bottom();
  translate([0, 0, bot_t]) for (i=[0:3]) button_dummy(i);
}
