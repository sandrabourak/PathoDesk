"""Opt-in PostgreSQL configuration. Importing the module opens no connection."""

import os
from zoneinfo import ZoneInfo

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import ArgumentError


def create_database_engine() -> Engine:
    """Create an engine with credential and SQL parameter logging disabled."""
    raw_url = os.environ.get("PATHODESK_DATABASE_URL")
    if not raw_url:
        raise ValueError("Set PATHODESK_DATABASE_URL to a PostgreSQL psycopg URL")
    try:
        url = make_url(raw_url)
    except ArgumentError:
        raise ValueError("Invalid PATHODESK_DATABASE_URL") from None
    if url.drivername != "postgresql+psycopg":
        raise ValueError("PATHODESK_DATABASE_URL must use postgresql+psycopg")
    return create_engine(url, hide_parameters=True, pool_pre_ping=True)


def laboratory_timezone() -> ZoneInfo:
    """Require the laboratory's IANA timezone before allocating identifiers."""
    name = os.environ.get("PATHODESK_LAB_TIMEZONE")
    if not name:
        raise ValueError("Set PATHODESK_LAB_TIMEZONE to the laboratory's IANA timezone")
    return ZoneInfo(name)
