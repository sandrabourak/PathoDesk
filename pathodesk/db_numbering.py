"""Allocate and insert numbered records inside caller-owned PostgreSQL transactions."""

from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from .db_models import AccessionCounter, Case, Specimen
from .numbering import (
    MAX_ANNUAL_SEQUENCE, format_accession, format_specimen_identifier,
    registration_year, specimen_suffix, valid_accession,
)

_MAX_SPECIMEN_SEQUENCE = 2_147_483_647


def _require_transaction(connection: Connection) -> None:
    if not connection.in_transaction() or connection.connection.driver_connection.autocommit:
        raise ValueError("Numbered registration requires a database transaction")


def insert_numbered_case(
    connection: Connection, registered_at: datetime, timezone: ZoneInfo, **values,
) -> UUID:
    """Insert a case with its next accession and return only the internal UUID.

    The caller owns the transaction and must create the permanent report in it.
    Retrieve the accession for publication only after successful commit.
    Use ordinary insertion for externally assigned accessions.
    """
    _require_transaction(connection)
    year = registration_year(registered_at, timezone)
    counters = AccessionCounter.__table__
    cases = Case.__table__
    advance = insert(counters).values(registration_year=year, last_sequence=1)
    advance = advance.on_conflict_do_update(
        index_elements=[counters.c.registration_year],
        set_={"last_sequence": counters.c.last_sequence + 1},
        where=counters.c.last_sequence < MAX_ANNUAL_SEQUENCE,
    ).returning(counters.c.last_sequence)

    while True:
        sequence = connection.scalar(advance)
        if sequence is None:
            raise OverflowError("Annual accession sequence exhausted")
        case_id = connection.scalar(
            insert(cases).values(
                **values, accession_number=format_accession(year, sequence), last_specimen_sequence=0,
            )
            .on_conflict_do_nothing(index_elements=[cases.c.accession_number])
            .returning(cases.c.id)
        )
        if case_id is not None:
            return case_id


def insert_numbered_specimen(connection: Connection, case_id: UUID, **values) -> UUID:
    """Insert a specimen and return only its UUID. Publish its identifier after commit."""
    _require_transaction(connection)
    cases = Case.__table__
    specimens = Specimen.__table__
    advance = (
        update(cases)
        .where(cases.c.id == case_id, cases.c.last_specimen_sequence < _MAX_SPECIMEN_SEQUENCE)
        .values(last_specimen_sequence=cases.c.last_specimen_sequence + 1)
        .returning(cases.c.accession_number, cases.c.last_specimen_sequence)
    )
    while True:
        row = connection.execute(advance).one_or_none()
        if row is None:
            exists = connection.scalar(select(cases.c.id).where(cases.c.id == case_id))
            if exists is None:
                raise ValueError("Cannot allocate a specimen for an unknown case")
            raise OverflowError("Case specimen sequence exhausted")
        accession, sequence = row
        if valid_accession(accession):
            identifier = format_specimen_identifier(accession, sequence)
        else:
            identifier = f"{accession}-{specimen_suffix(sequence)}"
        specimen_id = connection.scalar(
            insert(specimens).values(**values, case_id=case_id, identifier=identifier)
            .on_conflict_do_nothing(index_elements=[specimens.c.case_id, specimens.c.identifier])
            .returning(specimens.c.id)
        )
        if specimen_id is not None:
            return specimen_id
