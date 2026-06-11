"""Application shell: window, main loop, screen switching."""
from __future__ import annotations

import pygame

from poker import saves
from . import theme, sounds


class App:
    def __init__(self):
        pygame.init()
        self.settings = saves.load_settings()
        sounds.init()
        sounds.enabled = bool(self.settings.get("sound", True))
        pygame.display.set_caption("Poker Night - Texas Hold'em")
        try:
            flags = pygame.SCALED | pygame.RESIZABLE
            self.screen_surf = pygame.display.set_mode((theme.W, theme.H), flags)
        except pygame.error:
            self.screen_surf = pygame.display.set_mode((theme.W, theme.H))
        pygame.display.set_icon(self._make_icon())
        self.clock = pygame.time.Clock()
        self.running = True
        from .screens import MenuScreen
        self.screen = MenuScreen(self)

    def _make_icon(self):
        icon = pygame.Surface((32, 32), pygame.SRCALPHA)
        pygame.draw.rect(icon, (250, 250, 248), (4, 2, 24, 28), border_radius=4)
        from . import cardgfx
        cardgfx.draw_suit(icon, "s", 16, 16, 18)
        return icon

    def goto(self, screen):
        self.screen = screen

    def run(self):
        while self.running:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    # autosave a game in progress before closing
                    scr = self.screen
                    if scr.__class__.__name__ == "GameScreen":
                        try:
                            scr.save_game(quiet=True)
                        except Exception:
                            pass
                    self.running = False
                else:
                    self.screen.handle(event)
            self.screen.update()
            self.screen.draw(self.screen_surf)
            pygame.display.flip()
            self.clock.tick(60)
        pygame.quit()
