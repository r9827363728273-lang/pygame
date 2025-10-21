#!/usr/bin/env python3
"""
Snaks - a simple Snake-style game built with Pygame.

Run:
  python examples/snaks.py

Options:
  --width, --height     Board size in tiles (default 24 x 18)
  --tile-size           Pixel size of a tile (default 32)
  --speed               Moves per second (default 10)
  --grid                Show grid lines (default off)
  --wrap                Wrap at edges (default off)
  --headless            Use SDL dummy video driver and auto-exit quickly (CI)

Controls:
  Arrow Keys / WASD     Change direction
  P                     Pause / resume
  R                     Restart
  ESC or Q              Quit

This example is self-contained and does not use external assets.
"""
from __future__ import annotations

import argparse
import os
import random
import sys
from collections import deque
from dataclasses import dataclass
from typing import Deque, List, Optional, Set, Tuple

# Set a predictable random seed if running in headless/CI for determinism
DEFAULT_RANDOM_SEED = 1337


@dataclass(frozen=True)
class Point:
    x: int
    y: int

    def __add__(self, other: Tuple[int, int]) -> "Point":
        dx, dy = other
        return Point(self.x + dx, self.y + dy)


class Direction:
    UP = (0, -1)
    DOWN = (0, 1)
    LEFT = (-1, 0)
    RIGHT = (1, 0)

    @staticmethod
    def is_opposite(a: Tuple[int, int], b: Tuple[int, int]) -> bool:
        return a[0] == -b[0] and a[1] == -b[1]


class Snake:
    def __init__(self, start: Point, initial_length: int = 3, direction: Tuple[int, int] = Direction.RIGHT) -> None:
        self.direction: Tuple[int, int] = direction
        self.pending_growth: int = 0
        # Head at index 0 for convenient access
        body: List[Point] = [Point(start.x - i, start.y) for i in range(initial_length)]
        self.segments: Deque[Point] = deque(body)

    @property
    def head(self) -> Point:
        return self.segments[0]

    @property
    def body_set(self) -> Set[Point]:
        return set(self.segments)

    def set_direction(self, new_direction: Tuple[int, int]) -> None:
        if Direction.is_opposite(self.direction, new_direction) and len(self.segments) > 1:
            return
        if new_direction != self.direction:
            self.direction = new_direction

    def move(self, wrap_width: Optional[int] = None, wrap_height: Optional[int] = None) -> None:
        new_head = self.head + self.direction
        if wrap_width is not None and wrap_height is not None:
            new_head = Point(new_head.x % wrap_width, new_head.y % wrap_height)
        self.segments.appendleft(new_head)
        if self.pending_growth > 0:
            self.pending_growth -= 1
        else:
            self.segments.pop()

    def grow(self, amount: int = 1) -> None:
        self.pending_growth += amount

    def collided_with_self(self) -> bool:
        seen: Set[Point] = set()
        for part in self.segments:
            if part in seen:
                return True
            seen.add(part)
        return False


class Food:
    def __init__(self, position: Point) -> None:
        self.position = position


class SnakeGame:
    def __init__(
        self,
        tiles_wide: int = 24,
        tiles_high: int = 18,
        tile_size: int = 32,
        moves_per_second: int = 10,
        show_grid: bool = False,
        wrap_edges: bool = False,
        rng_seed: Optional[int] = None,
    ) -> None:
        import pygame  # local import to allow argparse help without pygame installed

        self.pygame = pygame
        self.rng = random.Random(rng_seed)

        # Board / rendering
        self.tiles_wide = tiles_wide
        self.tiles_high = tiles_high
        self.tile_size = tile_size
        self.width_px = tiles_wide * tile_size
        self.height_px = tiles_high * tile_size
        self.show_grid = show_grid
        self.wrap_edges = wrap_edges

        # Timing
        self.clock = pygame.time.Clock()
        self.moves_per_second = max(1, int(moves_per_second))
        self.move_interval_ms = int(1000 / self.moves_per_second)
        self.time_since_last_move = 0

        # State
        self.score = 0
        self.paused = False
        self.game_over = False
        self.snake: Snake
        self.food: Food

        # Visuals
        self.color_bg = (18, 18, 18)
        self.color_grid = (32, 32, 32)
        self.color_snake_head = (0, 200, 140)
        self.color_snake_body = (0, 160, 110)
        self.color_food = (240, 80, 80)
        self.color_text = (230, 230, 230)
        self.color_overlay = (0, 0, 0, 160)

        # Pygame init
        pygame.init()
        pygame.display.set_caption("Snaks - Pygame Snake")
        self.screen = pygame.display.set_mode((self.width_px, self.height_px))
        self.surface = pygame.Surface((self.width_px, self.height_px)).convert()
        self.font = pygame.font.SysFont("arial", max(16, tile_size - 12), bold=True)
        self.overlay_surface = pygame.Surface((self.width_px, self.height_px), flags=pygame.SRCALPHA)

        self.reset()

    # --- Game lifecycle --------------------------------------------------
    def reset(self) -> None:
        center = Point(self.tiles_wide // 3, self.tiles_high // 2)
        self.snake = Snake(center)
        self.score = 0
        self.paused = False
        self.game_over = False
        self.time_since_last_move = 0
        self.food = Food(self.random_empty_cell())

    def random_empty_cell(self) -> Point:
        occupied = self.snake.body_set if hasattr(self, "snake") else set()
        while True:
            p = Point(self.rng.randrange(self.tiles_wide), self.rng.randrange(self.tiles_high))
            if p not in occupied:
                return p

    def update(self, dt_ms: int) -> None:
        if self.paused or self.game_over:
            return
        self.time_since_last_move += dt_ms
        if self.time_since_last_move < self.move_interval_ms:
            return
        self.time_since_last_move %= self.move_interval_ms

        # Move snake
        self.snake.move(
            wrap_width=self.tiles_wide if self.wrap_edges else None,
            wrap_height=self.tiles_high if self.wrap_edges else None,
        )

        # Collision with walls (if not wrapping)
        if not self.wrap_edges:
            if not (0 <= self.snake.head.x < self.tiles_wide and 0 <= self.snake.head.y < self.tiles_high):
                self.game_over = True
                return

        # Collision with self
        if self.snake.collided_with_self():
            self.game_over = True
            return

        # Food eating
        if self.snake.head == self.food.position:
            self.snake.grow(1)
            self.score += 10
            self.food = Food(self.random_empty_cell())

    # --- Input ------------------------------------------------------------
    def handle_event(self, event) -> None:  # event: pygame.event.Event
        import pygame

        if event.type == pygame.QUIT:
            self.quit()
        elif event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_ESCAPE, pygame.K_q):
                self.quit()
            elif event.key in (pygame.K_p,):
                if not self.game_over:
                    self.paused = not self.paused
            elif event.key in (pygame.K_r,):
                self.reset()
            elif event.key in (pygame.K_UP, pygame.K_w):
                self.snake.set_direction(Direction.UP)
            elif event.key in (pygame.K_DOWN, pygame.K_s):
                self.snake.set_direction(Direction.DOWN)
            elif event.key in (pygame.K_LEFT, pygame.K_a):
                self.snake.set_direction(Direction.LEFT)
            elif event.key in (pygame.K_RIGHT, pygame.K_d):
                self.snake.set_direction(Direction.RIGHT)

    # --- Rendering --------------------------------------------------------
    def draw(self) -> None:
        import pygame

        self.surface.fill(self.color_bg)
        if self.show_grid:
            self._draw_grid()
        self._draw_food()
        self._draw_snake()
        self._draw_hud()
        if self.paused:
            self._draw_centered_message("PAUSED")
        if self.game_over:
            self._draw_game_over()
        self.screen.blit(self.surface, (0, 0))
        pygame.display.flip()

    def _draw_grid(self) -> None:
        import pygame

        for x in range(0, self.width_px, self.tile_size):
            pygame.draw.line(self.surface, self.color_grid, (x, 0), (x, self.height_px))
        for y in range(0, self.height_px, self.tile_size):
            pygame.draw.line(self.surface, self.color_grid, (0, y), (self.width_px, y))

    def _draw_snake(self) -> None:
        head_drawn = False
        for segment in self.snake.segments:
            rect = (
                segment.x * self.tile_size,
                segment.y * self.tile_size,
                self.tile_size,
                self.tile_size,
            )
            color = self.color_snake_head if not head_drawn else self.color_snake_body
            head_drawn = True
            self._draw_cell(rect, color)

    def _draw_food(self) -> None:
        x = self.food.position.x * self.tile_size
        y = self.food.position.y * self.tile_size
        rect = (x, y, self.tile_size, self.tile_size)
        self._draw_cell(rect, self.color_food)

    def _draw_cell(self, rect: Tuple[int, int, int, int], color: Tuple[int, int, int]) -> None:
        import pygame

        inset = max(2, self.tile_size // 8)
        inner = (
            rect[0] + inset,
            rect[1] + inset,
            rect[2] - inset * 2,
            rect[3] - inset * 2,
        )
        pygame.draw.rect(self.surface, color, inner, border_radius=max(2, inset))

    def _draw_hud(self) -> None:
        import pygame

        text = f"Score: {self.score}"
        surf = self.font.render(text, True, self.color_text)
        self.surface.blit(surf, (8, 8))

    def _draw_centered_message(self, message: str) -> None:
        import pygame

        self.overlay_surface.fill(self.color_overlay)
        text_surface = self.font.render(message, True, self.color_text)
        rect = text_surface.get_rect(center=(self.width_px // 2, self.height_px // 2))
        self.overlay_surface.blit(text_surface, rect)
        self.surface.blit(self.overlay_surface, (0, 0))

    def _draw_game_over(self) -> None:
        import pygame

        self.overlay_surface.fill(self.color_overlay)
        lines = [
            "GAME OVER",
            f"Final Score: {self.score}",
            "Press R to restart",
            "Press ESC or Q to quit",
        ]
        y = self.height_px // 2 - (len(lines) * self.font.get_height()) // 2
        for line in lines:
            text_surface = self.font.render(line, True, self.color_text)
            rect = text_surface.get_rect(center=(self.width_px // 2, y))
            self.overlay_surface.blit(text_surface, rect)
            y += self.font.get_height() + 4
        self.surface.blit(self.overlay_surface, (0, 0))

    # --- Utilities --------------------------------------------------------
    def quit(self) -> None:
        self.pygame.quit()
        sys.exit(0)

    # --- Game loop --------------------------------------------------------
    def run(self, headless_autoplay_seconds: Optional[float] = None) -> None:
        import pygame

        elapsed_autoplay_ms = 0
        while True:
            dt_ms = self.clock.tick(max(30, self.moves_per_second * 3))
            for event in pygame.event.get():
                self.handle_event(event)
            # Simple autoplay in headless mode so CI can run briefly
            if headless_autoplay_seconds is not None and not self.game_over:
                elapsed_autoplay_ms += dt_ms
                # Randomly change direction occasionally to keep it moving
                if self.rng.random() < 0.05:
                    self.snake.set_direction(self.rng.choice([Direction.UP, Direction.DOWN, Direction.LEFT, Direction.RIGHT]))
                if elapsed_autoplay_ms >= headless_autoplay_seconds * 1000:
                    # Exit cleanly after a short run
                    self.quit()
            self.update(dt_ms)
            self.draw()


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Snaks - a simple Snake game (Pygame)")
    parser.add_argument("--width", type=int, default=24, help="Board width in tiles")
    parser.add_argument("--height", type=int, default=18, help="Board height in tiles")
    parser.add_argument("--tile-size", type=int, default=32, help="Tile size in pixels")
    parser.add_argument("--speed", type=int, default=10, help="Moves per second")
    parser.add_argument("--grid", action="store_true", help="Show grid lines")
    parser.add_argument("--wrap", action="store_true", help="Wrap at edges instead of dying on walls")
    parser.add_argument("--headless", action="store_true", help="Use SDL dummy video driver for CI, auto-exit")
    parser.add_argument("--seed", type=int, default=None, help="Random seed (default: random; CI uses fixed seed)")
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> None:
    args = parse_args(argv)

    # Headless / CI friendly mode
    if args.headless:
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        # On some systems, audio init may fail in dummy; disable mixer
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

    # Delay Pygame import until after potential env var setup
    try:
        import pygame  # noqa: F401
    except Exception as exc:  # pragma: no cover - import error path
        print("Pygame import failed:", exc, file=sys.stderr)
        sys.exit(1)

    rng_seed = args.seed
    if rng_seed is None and args.headless:
        rng_seed = DEFAULT_RANDOM_SEED

    game = SnakeGame(
        tiles_wide=max(8, args.width),
        tiles_high=max(6, args.height),
        tile_size=max(12, args.tile_size),
        moves_per_second=max(1, args.speed),
        show_grid=args.grid,
        wrap_edges=args.wrap,
        rng_seed=rng_seed,
    )

    # In headless mode, run briefly then exit
    autoplay_seconds: Optional[float] = 3.0 if args.headless else None
    game.run(headless_autoplay_seconds=autoplay_seconds)


if __name__ == "__main__":
    main()
