"""The games this server offers. To add one, add its package and list it here."""

from gamer.game import Game
from gamer.games.othello.rules import Othello

GAMES: tuple[Game, ...] = (Othello(),)
