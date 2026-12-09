from balatro_bot.bots.base import Action, Bot
from balatro_bot.bots.lab_bot import LabBot
from balatro_bot.bots.random_bot import RandomBot

BOTS = {"random": RandomBot, "lab": LabBot}

__all__ = ["Action", "Bot", "RandomBot", "LabBot", "BOTS"]
