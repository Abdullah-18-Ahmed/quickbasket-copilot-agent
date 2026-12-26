"""Vercel entry point for the customer website and API."""

from copilot.api import create_app
from copilot.config import require_hosted_services

require_hosted_services()
app = create_app()
