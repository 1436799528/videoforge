"""VIDEOFORGE · GPU EXPLAINER — Scene 4: data moves from memory onto the chip.

Companion to gpu_roofline.py (Roofline scene covers compute vs bandwidth).
This scene covers the FIRST half of the bottleneck story: getting bytes off
DRAM and into the SM array. Original diagram, no third-party assets.
"""
from manim import *


class MemToChip(Scene):
    def construct(self):
        self.camera.background_color = "#0d1117"

        kicker = Text("THE DATA PATH", font_size=26, color="#9aa7bd").to_edge(UP, buff=0.55)
        kicker.set_opacity(0.0)
        self.play(FadeIn(kicker, shift=UP * 0.2), run_time=0.5)

        # Memory block (left), interconnect (centre), SM array (right)
        dram = RoundedRectangle(corner_radius=0.18, width=3.4, height=4.4,
                                stroke_color="#38bdf8", stroke_width=4,
                                fill_color="#161b22", fill_opacity=1.0)
        dram_label = Text("HBM / DRAM", font_size=34, color="#e8edf5").move_to(dram.get_top() + DOWN * 0.6)
        dram_sub = Text("off-chip", font_size=24, color="#9aa7bd").next_to(dram_label, DOWN, buff=0.25)
        dram_note = Text("~TB/s class\nshared by everything", font_size=20, color="#9aa7bd", line_spacing=0.9)
        dram_note.move_to(dram.get_center() + DOWN * 0.75)

        die = RoundedRectangle(corner_radius=0.18, width=5.2, height=4.4,
                               stroke_color="#2c3644", stroke_width=4,
                               fill_color="#161b22", fill_opacity=1.0)
        die_label = Text("GPU DIE", font_size=34, color="#e8edf5").move_to(die.get_top() + DOWN * 0.6)
        die_sub = Text("streaming multiprocessors", font_size=22, color="#9aa7bd").next_to(die_label, DOWN, buff=0.2)

        dram.move_to(LEFT * 4.3)
        die.move_to(RIGHT * 4.3)
        dram_label.move_to(dram.get_top() + DOWN * 0.6)
        dram_sub.next_to(dram_label, DOWN, buff=0.2)
        dram_note.move_to(dram.get_center() + DOWN * 0.8)
        die_label.move_to(die.get_top() + DOWN * 0.6)
        die_sub.next_to(die_label, DOWN, buff=0.2)

        self.play(FadeIn(dram, shift=RIGHT * 0.4), FadeIn(die, shift=LEFT * 0.4),
                  FadeIn(dram_label), FadeIn(dram_sub), FadeIn(dram_note),
                  FadeIn(die_label), FadeIn(die_sub), run_time=0.9)

        # SM array grid inside the die
        sm_cells = VGroup()
        for row in range(3):
            for col in range(4):
                cell = Square(side_length=0.62, stroke_color="#38bdf8", stroke_width=2,
                              fill_color="#1c2733", fill_opacity=1.0)
                cell.move_to(die.get_center() + RIGHT * (col - 1.5) * 1.05 + DOWN * (row - 0.6) * 1.05 + DOWN * 0.45)
                sm_cells.add(cell)
        self.play(LaggedStart(*[DrawBorderThenFill(c) for c in sm_cells],
                              lag_ratio=0.06, run_time=1.4))

        # Data packets streaming memory -> die
        arrow = Arrow(dram.get_right(), die.get_left(), buff=0.15,
                      stroke_width=8, color="#fbbf24", max_tip_length_to_length_ratio=0.18)
        wall = Text("BANDWIDTH WALL", font_size=30, color="#fbbf24", weight=BOLD)
        wall.next_to(arrow, UP, buff=0.35)
        self.play(GrowArrow(arrow), run_time=0.55)
        self.play(Write(wall), run_time=0.7)

        for _ in range(3):
            packet = Dot(radius=0.13, color="#a7f3d0").move_to(dram.get_right() + RIGHT * 0.2)
            self.add(packet)
            self.play(packet.animate.move_to(die.get_left() + LEFT * 0.2), run_time=0.55, rate_func=linear)
            self.remove(packet)

        # SM cells light up as data arrives
        self.play(sm_cells.animate.set_fill("#38bdf8", opacity=0.9),
                  sm_cells.animate.set_stroke("#38bdf8"), run_time=0.8)

        verdict = Text("Every FLOP waits on a byte.", font_size=32, color="#a7f3d0")
        verdict.to_edge(DOWN, buff=0.7)
        self.play(FadeIn(verdict, shift=UP * 0.3), run_time=0.6)
        self.wait(0.8)
