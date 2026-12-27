"""GPU roofline-model scene — original VIDEOFORGE animation for the GPU
Explainer demo. Uses only Text (no LaTeX dependency).
"""

from manim import *
import numpy as np


class Roofline(Scene):
    def construct(self):
        self.camera.background_color = "#0e1116"

        title = Text("THE ROOFLINE MODEL", font_size=54, weight=BOLD).set_color("#e8edf5")
        kicker = Text("VIDEOFORGE · GPU EXPLAINER", font_size=22).set_color("#38bdf8")
        kicker.to_edge(UP, buff=0.32)
        title.to_edge(UP, buff=1.05)
        self.play(FadeIn(kicker), run_time=0.5)
        self.play(Write(title), run_time=0.8)
        self.wait(0.4)

        axes = Axes(
            x_range=[0, 30, 5],
            y_range=[0, 90, 15],
            x_length=10.5,
            y_length=5.2,
            axis_config={"color": "#5b6a86", "stroke_width": 2.5},
        ).shift(DOWN * 0.7)
        x_label = Text("Operational intensity  (FLOP / byte)", font_size=24).next_to(axes.x_axis, DOWN, buff=0.35).set_color("#9aa7bd")
        y_label = Text("FP32 performance  (TFLOP/s)", font_size=24).rotate(90 * DEGREES).next_to(axes.y_axis, LEFT, buff=0.25).set_color("#9aa7bd")
        self.play(Create(axes), Write(x_label), Write(y_label), run_time=1.2)

        slope = 82.6 / 82.6  # 1 TB/s memory ceiling: performance = bandwidth × intensity (scaled)
        mem_line = axes.plot(lambda x: min(82.6, 1.0 * x * 2.75), x_range=[0, 30], color="#38bdf8")
        compute_roof = axes.plot(lambda x: 82.6 * np.ones_like(x), x_range=[0, 30], color="#f59e0b")

        mem_tag = Text("MEMORY ROOF  (≈ 1 TB/s)", font_size=20).set_color("#38bdf8")
        mem_tag.move_to(axes.c2p(11.5, 24)).rotate(np.arctan(2.75 / (10.5 / 30)) * 0.55)
        roof_tag = Text("COMPUTE ROOF  82.6 TFLOP/s", font_size=22).set_color("#f59e0b")
        roof_tag.next_to(axes.c2p(21, 82.6), DOWN, buff=0.1)

        self.play(Create(mem_line), run_time=1.4)
        self.play(Create(compute_roof), run_time=1.2)
        self.play(FadeIn(mem_tag), FadeIn(roof_tag), run_time=0.6)

        knee_x = 82.6 / 2.75
        knee = Dot(axes.c2p(knee_x, 82.6), radius=0.12).set_color("#a7f3d0")
        knee_label = Text("THE KNEE\nI ≈ 30 FLOP/B", font_size=20, line_spacing=0.9).set_color("#a7f3d0")
        knee_label.next_to(axes.c2p(knee_x, 82.6), DOWN, buff=0.35)
        self.play(FadeIn(knee), Write(knee_label), run_time=0.9)
        self.wait(0.8)

        verdict = Text("FEED THE GPU — OR IT STARVES", font_size=40, weight=BOLD).set_color("#e8edf5")
        verdict.to_edge(DOWN, buff=0.35)
        self.play(FadeIn(verdict, shift=UP * 0.2), run_time=0.7)
        self.wait(1.6)
