"""Read & Validate safety workflow for modifying database operations.

Enforces the mandatory Read → Validate → Confirm → Execute sequence for
UPDATE, PATCH, and DELETE operations:
1. Read Before Write: Pre-reads target records to verify existence and targeting.
2. Dependency Analysis: Inspects foreign keys and child tables for blocking constraints.
3. Impact Assessment: Returns affected records, counts, dependent records, and risk level.
4. Validation Finding Handling: Halts on blocking errors (0 records, FK violations, missing WHERE).
5. Post-Execution Verification: Confirms actual outcome matches expectation.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

import sqlglot
from sqlglot import exp

from app.connectors.base import DatabaseConnector
from app.logging import get_logger
from app.schema.models import DatabaseSchema

logger = get_logger(__name__)


@dataclass
class SafetyImpactReport:
    """Detailed pre-write impact analysis for UPDATE and DELETE operations."""

    operation: str = ""  # UPDATE | DELETE | OTHER
    target_table: str = ""
    where_clause: str = ""
    affected_count: int = 0
    affected_records: list[dict[str, Any]] = field(default_factory=list)
    dependent_records: dict[str, int] = field(default_factory=dict)
    constraints: list[str] = field(default_factory=list)
    potential_side_effects: list[str] = field(default_factory=list)
    validation_errors: list[str] = field(default_factory=list)
    risk_assessment: str = "safe"  # safe | moderate | high | blocked
    is_safe_to_proceed: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ReadAndValidateCapability:
    """Pre-write read, dependency inspection, impact analysis, and verification."""

    def __init__(self, dialect: str = "postgres") -> None:
        self._dialect = dialect

    def analyze_and_read(
        self,
        connector: DatabaseConnector,
        connection_id: str,
        sql: str,
        schema: DatabaseSchema | None = None,
    ) -> SafetyImpactReport:
        """Run pre-write read and impact analysis on a proposed SQL query."""
        report = SafetyImpactReport()

        # 1. Parse statement
        try:
            statements = sqlglot.parse(sql, dialect=self._dialect)
            if not statements or statements[0] is None:
                report.validation_errors.append("Invalid or empty SQL statement.")
                report.is_safe_to_proceed = False
                report.risk_assessment = "blocked"
                return report
            stmt = statements[0]
        except Exception as exc:
            report.validation_errors.append(f"Failed to parse SQL: {exc}")
            report.is_safe_to_proceed = False
            report.risk_assessment = "blocked"
            return report

        # 2. Determine operation
        if isinstance(stmt, exp.Delete):
            report.operation = "DELETE"
        elif isinstance(stmt, exp.Update):
            report.operation = "UPDATE"
        else:
            # Non-destructive / non-modifying statement (SELECT / INSERT)
            report.operation = "OTHER"
            report.is_safe_to_proceed = True
            report.risk_assessment = "safe"
            return report

        # 3. Extract table and WHERE clause
        target_table = stmt.this.sql(dialect=self._dialect)
        report.target_table = target_table

        where_node = stmt.find(exp.Where)
        if not where_node:
            report.validation_errors.append(
                f"{report.operation} statement has no WHERE clause; this would modify or delete ALL records."
            )
            report.is_safe_to_proceed = False
            report.risk_assessment = "blocked"
            return report

        where_sql = where_node.sql(dialect=self._dialect)
        report.where_clause = where_sql

        # 4. Read Before Write — Query matching records from the database
        try:
            count_query = f"SELECT count(*) AS total_count FROM {target_table} {where_sql}"
            count_res = connector.execute(count_query, timeout=10)
            if count_res.error:
                report.validation_errors.append(f"Pre-read count failed: {count_res.error}")
                report.is_safe_to_proceed = False
                report.risk_assessment = "blocked"
                return report

            total_count = 0
            if count_res.rows:
                first_row = count_res.rows[0]
                total_count = int(next(iter(first_row.values())) if first_row else 0)

            report.affected_count = total_count

            # Read sample of matching records
            read_query = f"SELECT * FROM {target_table} {where_sql} LIMIT 25"
            read_res = connector.execute(read_query, timeout=10, max_rows=25)
            report.affected_records = read_res.rows if read_res.rows else []

        except Exception as exc:
            logger.error("Pre-read execution failed: %s", exc)
            report.validation_errors.append(f"Could not read records from target database: {exc}")
            report.is_safe_to_proceed = False
            report.risk_assessment = "blocked"
            return report

        # 5. Check if any records exist
        if report.affected_count == 0:
            report.validation_errors.append(
                f"No matching records found in '{target_table}' to {report.operation.lower()}."
            )
            report.is_safe_to_proceed = False
            report.risk_assessment = "blocked"
            return report

        # 6. Dependency & Relationship Analysis
        if schema:
            self._analyze_dependencies(connector, schema, report)

        # 7. Overall Risk Assessment
        if report.validation_errors:
            report.is_safe_to_proceed = False
            report.risk_assessment = "blocked"
        elif report.dependent_records or report.affected_count > 1 or report.operation == "DELETE":
            report.is_safe_to_proceed = True
            report.risk_assessment = "high"
            if report.affected_count > 1:
                report.potential_side_effects.append(
                    f"This operation will modify {report.affected_count} records simultaneously."
                )
        else:
            report.is_safe_to_proceed = True
            report.risk_assessment = "moderate"

        return report

    def _analyze_dependencies(
        self,
        connector: DatabaseConnector,
        schema: DatabaseSchema,
        report: SafetyImpactReport,
    ) -> None:
        """Inspect schema relationships and child tables referencing target records."""
        bare_target = report.target_table.split(".")[-1].strip('"').lower()



        # Find relationships pointing to target_table
        incoming_rels = [
            rel for rel in schema.relationships
            if rel.to_entity.split(".")[-1].strip('"').lower() == bare_target
        ]

        for rel in incoming_rels:
            report.constraints.append(
                f"Foreign key '{rel.name}': {rel.from_entity}.{rel.from_field} references {rel.to_entity}.{rel.to_field}"
            )

        # If deleting records, check whether dependent rows exist in child tables
        if report.operation == "DELETE" and incoming_rels and report.affected_records:
            for rel in incoming_rels:
                to_field = rel.to_field
                # Collect key values from affected records
                key_values = [
                    row.get(to_field)
                    for row in report.affected_records
                    if row.get(to_field) is not None
                ]
                if not key_values:
                    continue

                formatted_keys = []
                for val in set(key_values):
                    if isinstance(val, (int, float)):
                        formatted_keys.append(str(val))
                    else:
                        escaped = str(val).replace("'", "''")
                        formatted_keys.append(f"'{escaped}'")

                keys_in = ", ".join(formatted_keys)
                child_query = (
                    f"SELECT count(*) AS dep_count FROM {rel.from_entity} "
                    f"WHERE {rel.from_field} IN ({keys_in})"
                )
                try:
                    dep_res = connector.execute(child_query, timeout=5)
                    if dep_res.rows:
                        dep_count = int(next(iter(dep_res.rows[0].values())))
                        if dep_count > 0:
                            report.dependent_records[rel.from_entity] = dep_count
                            report.potential_side_effects.append(
                                f"{dep_count} related record(s) exist in child table '{rel.from_entity}'."
                            )
                            # Foreign key integrity blocker
                            report.validation_errors.append(
                                f"Cannot delete: {dep_count} dependent record(s) exist in '{rel.from_entity}' referencing this record. "
                                f"Deleting will violate foreign key constraint '{rel.name}'."
                            )
                except Exception as exc:
                    logger.warning("Could not check dependent table '%s': %s", rel.from_entity, exc)

    def verify_execution(
        self,
        connector: DatabaseConnector,
        sql: str,
        pre_report: SafetyImpactReport,
        execution_result: dict[str, Any],
    ) -> dict[str, Any]:
        """Post-execution verification comparing expected vs actual outcome."""
        if execution_result.get("status") != "success":
            return {
                "verified": False,
                "status": "failed",
                "error": execution_result.get("error", "Execution failed"),
                "diagnosis": "Database returned an error during execution. No subsequent actions attempted.",
            }

        rows_affected = execution_result.get("rows_affected", 0)
        expected = pre_report.affected_count

        verification = {
            "verified": True,
            "status": "success",
            "expected_affected": expected,
            "actual_affected": rows_affected,
            "operation": pre_report.operation,
            "target_table": pre_report.target_table,
            "diagnosis": "",
        }

        if rows_affected != expected:
            verification["verified"] = False
            verification["status"] = "mismatch"
            verification["diagnosis"] = (
                f"Discrepancy: Expected to modify {expected} records, but {rows_affected} records were affected."
            )
            return verification

        # Follow-up check: for DELETE, verify remaining count is 0
        if pre_report.operation == "DELETE" and pre_report.target_table and pre_report.where_clause:
            try:
                check_query = f"SELECT count(*) AS remaining FROM {pre_report.target_table} {pre_report.where_clause}"
                check_res = connector.execute(check_query, timeout=5)
                if check_res.rows:
                    remaining = int(next(iter(check_res.rows[0].values())))
                    if remaining != 0:
                        verification["verified"] = False
                        verification["status"] = "incomplete"
                        verification["diagnosis"] = f"Verification check found {remaining} record(s) still remaining after delete."
                        return verification
            except Exception as exc:
                logger.warning("Post-execution verification query failed: %s", exc)

        verification["diagnosis"] = (
            f"Successfully verified: {rows_affected} record(s) were correctly {pre_report.operation.lower()}d."
        )
        return verification
