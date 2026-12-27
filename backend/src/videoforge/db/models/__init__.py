"""ORM entity registry.

Importing this module registers every entity with the declarative metadata
used by Alembic and the session factory.
"""

from videoforge.db.models.agent import Agent
from videoforge.db.models.editing import EditingJob, Export, ProductionTask
from videoforge.db.models.log import Log, Setting
from videoforge.db.models.media import MediaAsset, Transcript, Voiceover
from videoforge.db.models.project import Project
from videoforge.db.models.research import ResearchSource, Trend
from videoforge.db.models.script import Scene, Script
from videoforge.db.models.skill import Skill

__all__ = [
    "Agent",
    "EditingJob",
    "Export",
    "ProductionTask",
    "Log",
    "Setting",
    "MediaAsset",
    "Transcript",
    "Voiceover",
    "Project",
    "ResearchSource",
    "Trend",
    "Scene",
    "Script",
    "Skill",
]
