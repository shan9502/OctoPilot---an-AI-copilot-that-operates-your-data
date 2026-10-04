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
from enum import Enum
from typing import Any

import sqlglot
from sqlglot import exp

from app.connectors.base import DatabaseConnector
from app.logging import get_logger
from app.schema.models import DatabaseSchema

logger = get_logger(__name__)


class OverlapStatus(str, Enum):
    """Classification of mutation target overlap across CTE branches."""

    NONE = "NONE"
    CONFIRMED_OVERLAP = "CONFIRMED_OVERLAP"
    PROVABLY_DISJOINT = "PROVABLY_DISJOINT"
    UNKNOWN = "UNKNOWN"


def get_conjuncts(node: exp.Expression | None) -> list[exp.Expression]:
    """Break an expression down into a list of AND-conjuncts."""
    if node is None:
        return []
    if isinstance(node, (exp.Where, exp.Paren)):
        return get_conjuncts(node.this)
    if isinstance(node, exp.And):
        return get_conjuncts(node.this) + get_conjuncts(node.expression)
    return [node]


def get_disjuncts(node: exp.Expression | None) -> list[exp.Expression]:
    """Break an expression down into a list of OR-disjuncts."""
    if node is None:
        return []
    if isinstance(node, (exp.Where, exp.Paren)):
        return get_disjuncts(node.this)
    if isinstance(node, exp.Or):
        return get_disjuncts(node.this) + get_disjuncts(node.expression)
    return [node]


def extract_col_key(node: exp.Expression) -> str | None:
    """Extract clean column name from a column expression (alias-invariant)."""
    if isinstance(node, exp.Column):
        return node.name.lower().strip('"')
    return None


def extract_literal_val(node: exp.Expression) -> str | int | float | bool | None:
    """Extract literal scalar value from AST node."""
    if isinstance(node, exp.Literal):
        if node.is_number:
            val_str = node.this
            try:
                return int(val_str) if "." not in val_str else float(val_str)
            except ValueError:
                return val_str
        return node.this
    if isinstance(node, exp.Boolean):
        return node.this
    return None


def are_conjuncts_contradictory(c1: exp.Expression, c2: exp.Expression) -> tuple[bool, str]:
    """Test if two individual conjuncts contradict each other on the same attribute."""
    # 1. Check IS NULL vs IS NOT NULL
    def _is_null_col(node: exp.Expression) -> str | None:
        if isinstance(node, exp.Is) and not node.args.get("negate") and isinstance(node.expression, exp.Null):
            return extract_col_key(node.this)
        return None

    def _is_not_null_col(node: exp.Expression) -> str | None:
        if isinstance(node, exp.Is) and node.args.get("negate") and isinstance(node.expression, exp.Null):
            return extract_col_key(node.this)
        if isinstance(node, exp.Not) and isinstance(node.this, exp.Is) and isinstance(node.this.expression, exp.Null):
            return extract_col_key(node.this.this)
        return None

    col_null = _is_null_col(c1) or _is_null_col(c2)
    col_not_null = _is_not_null_col(c2) if _is_null_col(c1) else _is_not_null_col(c1)
    if col_null and col_not_null and col_null == col_not_null:
        return True, f"Attribute '{col_null}' cannot be both NULL and NOT NULL"

    # 2. Check col = L1 vs col = L2
    if isinstance(c1, exp.EQ) and isinstance(c2, exp.EQ):
        col1 = extract_col_key(c1.this) or extract_col_key(c1.expression)
        lit1 = extract_literal_val(c1.expression) if extract_col_key(c1.this) else extract_literal_val(c1.this)
        col2 = extract_col_key(c2.this) or extract_col_key(c2.expression)
        lit2 = extract_literal_val(c2.expression) if extract_col_key(c2.this) else extract_literal_val(c2.this)
        if col1 and col2 and col1 == col2 and lit1 is not None and lit2 is not None:
            if lit1 != lit2:
                return True, f"Attribute '{col1}' has mutually exclusive constants ({lit1!r} vs {lit2!r})"

    # 3. Check col = L1 vs col != L1
    if (isinstance(c1, exp.EQ) and isinstance(c2, exp.NEQ)) or (isinstance(c1, exp.NEQ) and isinstance(c2, exp.EQ)):
        eq_node = c1 if isinstance(c1, exp.EQ) else c2
        neq_node = c2 if isinstance(c1, exp.EQ) else c1
        col_eq = extract_col_key(eq_node.this) or extract_col_key(eq_node.expression)
        lit_eq = extract_literal_val(eq_node.expression) if extract_col_key(eq_node.this) else extract_literal_val(eq_node.this)
        col_neq = extract_col_key(neq_node.this) or extract_col_key(neq_node.expression)
        lit_neq = extract_literal_val(neq_node.expression) if extract_col_key(neq_node.this) else extract_literal_val(neq_node.this)
        if col_eq and col_neq and col_eq == col_neq and lit_eq is not None and lit_eq == lit_neq:
            return True, f"Attribute '{col_eq}' cannot be both equal and not equal to {lit_eq!r}"

    # 4. Check IN operators
    in1 = c1 if isinstance(c1, exp.In) else None
    in2 = c2 if isinstance(c2, exp.In) else None
    if in1 and in2:
        col1 = extract_col_key(in1.this)
        col2 = extract_col_key(in2.this)
        if col1 and col1 == col2:
            vals1 = {extract_literal_val(e) for e in in1.expressions}
            vals2 = {extract_literal_val(e) for e in in2.expressions}
            if None not in vals1 and None not in vals2 and vals1.isdisjoint(vals2):
                return True, f"Attribute '{col1}' has disjoint IN sets ({vals1} vs {vals2})"

    if (in1 and isinstance(c2, exp.EQ)) or (in2 and isinstance(c1, exp.EQ)):
        in_node = in1 or in2
        eq_node = c2 if in1 else c1
        col_in = extract_col_key(in_node.this)
        col_eq = extract_col_key(eq_node.this) or extract_col_key(eq_node.expression)
        lit_eq = extract_literal_val(eq_node.expression) if extract_col_key(eq_node.this) else extract_literal_val(eq_node.this)
        if col_in and col_eq and col_in == col_eq and lit_eq is not None:
            vals_in = {extract_literal_val(e) for e in in_node.expressions}
            if None not in vals_in and lit_eq not in vals_in:
                return True, f"Attribute '{col_in}' value {lit_eq!r} not in allowed IN set {vals_in}"

    # 5. Ranges (<, <=, >, >=)
    if isinstance(c1, (exp.LT, exp.LTE)) and isinstance(c2, (exp.GT, exp.GTE)):
        col1 = extract_col_key(c1.this)
        col2 = extract_col_key(c2.this)
        val1 = extract_literal_val(c1.expression)
        val2 = extract_literal_val(c2.expression)
        if col1 and col1 == col2 and isinstance(val1, (int, float)) and isinstance(val2, (int, float)):
            if isinstance(c1, exp.LT) and isinstance(c2, exp.GT) and val1 <= val2:
                return True, f"Attribute '{col1}' has disjoint ranges (< {val1} vs > {val2})"
            if (isinstance(c1, exp.LTE) or isinstance(c2, exp.GTE)) and val1 < val2:
                return True, f"Attribute '{col1}' has disjoint ranges (<= {val1} vs >= {val2})"

    if isinstance(c2, (exp.LT, exp.LTE)) and isinstance(c1, (exp.GT, exp.GTE)):
        return are_conjuncts_contradictory(c2, c1)

    return False, ""


def has_subqueries_or_complex_expressions(node: exp.Expression) -> tuple[bool, str]:
    """Check if expression contains subqueries or complex functions that prevent static disjointness proof."""
    if node.find(exp.Select) or node.find(exp.Subquery) or node.find(exp.Exists):
        return True, "Contains subquery or EXISTS"
    for f in node.find_all(exp.Anonymous):
        return True, f"Contains function '{f.this}'"
    for f in node.find_all(exp.Func):
        if not isinstance(f, (exp.And, exp.Or, exp.Not, exp.Binary, exp.Predicate, exp.Cast)):
            return True, f"Contains function '{f.key}'"
    return False, ""


def prove_predicates_disjoint(w1: str, w2: str, dialect: str = "postgres") -> tuple[bool, str]:
    """Prove whether two WHERE predicates are mathematically disjoint from static AST."""
    if not w1 or not w2:
        return False, "Missing WHERE clause"
    try:
        t1 = sqlglot.parse_one(f"SELECT * FROM t WHERE {w1}", dialect=dialect)
        t2 = sqlglot.parse_one(f"SELECT * FROM t WHERE {w2}", dialect=dialect)
        where1 = t1.find(exp.Where)
        where2 = t2.find(exp.Where)
        if not where1 or not where2:
            return False, "No WHERE clause found"
    except Exception as exc:
        return False, f"AST parsing failed: {exc}"

    complex1, reason1 = has_subqueries_or_complex_expressions(where1.this)
    if complex1:
        return False, reason1
    complex2, reason2 = has_subqueries_or_complex_expressions(where2.this)
    if complex2:
        return False, reason2

    disj1 = get_disjuncts(where1.this)
    disj2 = get_disjuncts(where2.this)

    reasons = []
    for d1 in disj1:
        for d2 in disj2:
            conj1 = get_conjuncts(d1)
            conj2 = get_conjuncts(d2)
            pair_disjoint = False
            for c1 in conj1:
                for c2 in conj2:
                    is_contra, contra_reason = are_conjuncts_contradictory(c1, c2)
                    if is_contra:
                        pair_disjoint = True
                        reasons.append(contra_reason)
                        break
                if pair_disjoint:
                    break
            if not pair_disjoint:
                return False, f"Disjuncts ({d1.sql(dialect=dialect)}) and ({d2.sql(dialect=dialect)}) have no provable contradiction"

    return True, "; ".join(dict.fromkeys(reasons))


@dataclass
class MutationTarget:
    """Represents a discrete database mutation target within a statement or CTE."""

    operation: str  # INSERT | UPDATE | DELETE
    table: str
    where_clause: str = ""
    set_clauses: dict[str, str] = field(default_factory=dict)
    columns: list[str] = field(default_factory=list)
    values: list[list[str]] = field(default_factory=list)
    from_clause: str = ""
    joins: list[str] = field(default_factory=list)
    select_conditions: list[str] = field(default_factory=list)


def extract_mutations(sql: str, dialect: str = "postgres") -> list[MutationTarget]:
    """Extract all mutation targets (INSERT, UPDATE, DELETE) across main statements and CTEs."""
    try:
        statements = sqlglot.parse(sql, dialect=dialect)
        if not statements or statements[0] is None:
            return []
        root = statements[0]
    except Exception:
        return []

    # Map CTE aliases to their filter WHERE clauses for inference in downstream operations
    cte_where_map: dict[str, str] = {}
    for cte in root.find_all(exp.CTE):
        cte_name = cte.alias
        sub_mod = cte.find(exp.Update) or cte.find(exp.Insert) or cte.find(exp.Delete)
        if sub_mod:
            where_node = sub_mod.find(exp.Where)
            if where_node:
                cte_where_map[cte_name] = where_node.this.sql(dialect=dialect)

    mutations: list[MutationTarget] = []

    # 1. Collect UPDATE statements
    for upd in root.find_all(exp.Update):
        table = upd.this.sql(dialect=dialect) if upd.this else ""
        where_node = upd.find(exp.Where)
        where_sql = where_node.sql(dialect=dialect) if where_node else ""

        set_clauses: dict[str, str] = {}
        for expr in upd.expressions:
            if isinstance(expr, exp.EQ):
                col = expr.this.sql(dialect=dialect)
                val = expr.expression.sql(dialect=dialect)
                set_clauses[col] = val

        from_node = upd.find(exp.From)
        from_clause = ""
        if from_node:
            from_parts = [from_node.this.sql(dialect=dialect)] if from_node.this else []
            from_parts.extend(e.sql(dialect=dialect) for e in from_node.expressions)
            from_clause = ", ".join(from_parts)

        joins = [j.sql(dialect=dialect) for j in upd.find_all(exp.Join)]

        mutations.append(
            MutationTarget(
                operation="UPDATE",
                table=table,
                where_clause=where_sql,
                set_clauses=set_clauses,
                from_clause=from_clause,
                joins=joins,
            )
        )

    # 2. Collect DELETE statements
    for d in root.find_all(exp.Delete):
        table = d.this.sql(dialect=dialect) if d.this else ""
        where_node = d.find(exp.Where)
        where_sql = where_node.sql(dialect=dialect) if where_node else ""
        mutations.append(
            MutationTarget(
                operation="DELETE",
                table=table,
                where_clause=where_sql,
            )
        )

    # 3. Collect INSERT statements
    for ins in root.find_all(exp.Insert):
        schema_node = ins.this
        if isinstance(schema_node, exp.Schema):
            table = schema_node.this.sql(dialect=dialect)
            cols = [col.sql(dialect=dialect) for col in schema_node.expressions]
        elif schema_node:
            table = schema_node.sql(dialect=dialect)
            cols = []
        else:
            table = ""
            cols = []

        vals: list[list[str]] = []
        select_conds: list[str] = []

        if isinstance(ins.expression, exp.Values):
            for tup in ins.expression.expressions:
                if isinstance(tup, exp.Tuple):
                    vals.append([elem.sql(dialect=dialect) for elem in tup.expressions])
        elif isinstance(ins.expression, exp.Select):
            sel = ins.expression
            target_cols_set = {c.strip('"').lower() for c in cols}

            # Extract literals from SELECT projections matching target columns
            if cols and len(cols) == len(sel.expressions):
                for col_name, expr in zip(cols, sel.expressions):
                    if isinstance(expr, exp.Literal):
                        select_conds.append(f"{col_name} = {expr.sql(dialect=dialect)}")

            # Extract WHERE filters from the SELECT query only if they match a target table column
            sel_where = sel.find(exp.Where)
            if sel_where:
                def get_conditions(node: exp.Expression | None) -> list[exp.Expression]:
                    if not node:
                        return []
                    if isinstance(node, exp.Where):
                        return get_conditions(node.this)
                    if isinstance(node, exp.And):
                        return get_conditions(node.this) + get_conditions(node.expression)
                    return [node]

                for cond in get_conditions(sel_where):
                    if isinstance(cond, exp.EQ):
                        raw_col = cond.this.sql(dialect=dialect).strip('"').lower()
                        bare_col = raw_col.split(".")[-1]
                        if bare_col in target_cols_set:
                            val_sql = cond.expression.sql(dialect=dialect)
                            select_conds.append(f"{bare_col} = {val_sql}")
            else:
                # If SELECT reads from a CTE, inherit unambiguous entity key filters matching target columns
                from_tbl = sel.find(exp.Table)
                if from_tbl and from_tbl.name in cte_where_map:
                    cte_filt = cte_where_map[from_tbl.name]
                    projected_cols = {c.split(" = ")[0].strip().lower() for c in select_conds}
                    sub_conds = [c.strip() for c in cte_filt.split(" AND ")]
                    for sc in sub_conds:
                        if " = " in sc:
                            raw_sc_col = sc.split(" = ")[0].strip().lower()
                            bare_sc_col = raw_sc_col.split(".")[-1]
                            val_sc = sc.split(" = ")[1].strip()
                            if bare_sc_col in target_cols_set and bare_sc_col not in projected_cols:
                                select_conds.append(f"{bare_sc_col} = {val_sc}")

        mutations.append(
            MutationTarget(
                operation="INSERT",
                table=table,
                columns=cols,
                values=vals,
                select_conditions=select_conds,
            )
        )

    return mutations


@dataclass
class SafetyImpactReport:
    """Detailed pre-write impact analysis for UPDATE and DELETE operations."""

    operation: str = ""  # UPDATE | DELETE | CTE | OTHER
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
    mutations: list[dict[str, Any]] = field(default_factory=list)
    has_overlapping_mutations: bool = False
    overlapping_mutation_details: list[dict[str, Any]] = field(default_factory=list)
    overlap_status: str = OverlapStatus.NONE.value  # NONE | CONFIRMED_OVERLAP | PROVABLY_DISJOINT | UNKNOWN
    overlap_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ReadAndValidateCapability:
    """Pre-write read, dependency inspection, impact analysis, and verification."""

    def __init__(
        self,
        dialect: str = "postgres",
        reject_overlapping_mutations: bool = True,
        block_unknown_overlap: bool = False,
    ) -> None:
        self._dialect = dialect
        self.reject_overlapping_mutations = reject_overlapping_mutations
        self.block_unknown_overlap = block_unknown_overlap

    def prove_predicates_disjoint(self, w1: str, w2: str) -> tuple[bool, str]:
        """Test whether two WHERE predicates are provably disjoint from static AST."""
        return prove_predicates_disjoint(w1, w2, dialect=self._dialect)

    def extract_mutations(self, sql: str) -> list[MutationTarget]:
        """Extract mutation targets from SQL using capability dialect."""
        return extract_mutations(sql, dialect=self._dialect)

    def analyze_and_read(
        self,
        connector: DatabaseConnector,
        connection_id: str,
        sql: str,
        schema: DatabaseSchema | None = None,
        *,
        reject_overlapping_mutations: bool | None = None,
        block_unknown_overlap: bool | None = None,
    ) -> SafetyImpactReport:
        """Run pre-write read and impact analysis on a proposed SQL query."""
        report = SafetyImpactReport()
        should_reject = (
            self.reject_overlapping_mutations
            if reject_overlapping_mutations is None
            else reject_overlapping_mutations
        )
        should_block_unknown = (
            self.block_unknown_overlap
            if block_unknown_overlap is None
            else block_unknown_overlap
        )

        mutations = self.extract_mutations(sql)
        modifying_mutations = [m for m in mutations if m.operation in {"UPDATE", "DELETE"}]

        if not modifying_mutations:
            # Check if statement is parseable at all
            try:
                statements = sqlglot.parse(sql, dialect=self._dialect)
                if not statements or statements[0] is None:
                    report.validation_errors.append("Invalid or empty SQL statement.")
                    report.is_safe_to_proceed = False
                    report.risk_assessment = "blocked"
                    return report
            except Exception as exc:
                report.validation_errors.append(f"Failed to parse SQL: {exc}")
                report.is_safe_to_proceed = False
                report.risk_assessment = "blocked"
                return report

            # Non-destructive / non-modifying statement (SELECT or pure INSERT)
            report.operation = "OTHER"
            report.is_safe_to_proceed = True
            report.risk_assessment = "safe"
            return report

        # Set operation and target labels early
        if len(modifying_mutations) == 1:
            report.operation = modifying_mutations[0].operation
            report.target_table = modifying_mutations[0].table
            report.where_clause = modifying_mutations[0].where_clause
        else:
            ops = set(m.operation for m in modifying_mutations)
            report.operation = modifying_mutations[0].operation if len(ops) == 1 else "CTE"
            report.target_table = ", ".join(dict.fromkeys(m.table for m in modifying_mutations))
            report.where_clause = " ; ".join(m.where_clause for m in modifying_mutations if m.where_clause)

        # Pre-read and inspect each modifying mutation
        for m in modifying_mutations:
            if not m.where_clause:
                report.validation_errors.append(
                    f"{m.operation} statement has no WHERE clause; this would modify or delete ALL records."
                )
                report.is_safe_to_proceed = False
                report.risk_assessment = "blocked"
                return report

            try:
                count_query = f"SELECT count(*) AS total_count FROM {m.table} {m.where_clause}"
                count_res = connector.execute(count_query, timeout=10)
                if count_res.error:
                    report.validation_errors.append(f"Pre-read count failed on '{m.table}': {count_res.error}")
                    report.is_safe_to_proceed = False
                    report.risk_assessment = "blocked"
                    return report

                total_count = 0
                if count_res.rows:
                    first_row = count_res.rows[0]
                    total_count = int(next(iter(first_row.values())) if first_row else 0)

                if total_count == 0:
                    report.validation_errors.append(
                        f"No matching records found in '{m.table}' to {m.operation.lower()}."
                    )
                    report.is_safe_to_proceed = False
                    report.risk_assessment = "blocked"
                    return report

                report.affected_count += total_count

                # Read sample of matching records
                read_query = f"SELECT * FROM {m.table} {m.where_clause} LIMIT 25"
                read_res = connector.execute(read_query, timeout=10, max_rows=25)
                if read_res.rows:
                    report.affected_records.extend(read_res.rows)

                # Schema dependency analysis for this table
                if schema:
                    self._analyze_dependencies(
                        connector,
                        schema,
                        report,
                        target_table=m.table,
                        operation=m.operation,
                    )

            except Exception as exc:
                logger.error("Pre-read execution failed on '%s': %s", m.table, exc)
                report.validation_errors.append(f"Could not read records from target database: {exc}")
                report.is_safe_to_proceed = False
                report.risk_assessment = "blocked"
                return report

        # Check for overlapping mutation targets across concurrent CTE branches on the same table
        table_mutations: dict[str, list[MutationTarget]] = {}
        for m in modifying_mutations:
            tbl_key = m.table.split(".")[-1].strip('"').split(" ")[0].lower()
            table_mutations.setdefault(tbl_key, []).append(m)

        for tbl_key, branch_muts in table_mutations.items():
            if len(branch_muts) < 2:
                continue

            for i in range(len(branch_muts)):
                for j in range(i + 1, len(branch_muts)):
                    m1 = branch_muts[i]
                    m2 = branch_muts[j]
                    p1 = self._strip_where(m1.where_clause)
                    p2 = self._strip_where(m2.where_clause)

                    # 1. Missing WHERE clause
                    if not p1 or not p2:
                        report.overlap_status = OverlapStatus.CONFIRMED_OVERLAP.value
                        report.overlap_reason = f"Unconstrained mutation on '{m1.table}' affects all rows."
                        report.has_overlapping_mutations = True
                        if should_reject:
                            report.validation_errors.append(
                                f"Conflicting CTE mutations on '{m1.table}': statement lacking WHERE clause affects all rows."
                            )
                            report.is_safe_to_proceed = False
                            report.risk_assessment = "blocked"
                        else:
                            report.risk_assessment = "high"
                        continue

                    # 2. Identical normalized WHERE
                    is_identical = (p1.strip().lower() == p2.strip().lower())
                    if is_identical:
                        report.overlap_status = OverlapStatus.CONFIRMED_OVERLAP.value
                        report.overlap_reason = f"Identical WHERE predicates ({p1}) target the exact same row(s)."
                        report.has_overlapping_mutations = True
                        err_msg = (
                            f"Conflicting CTE mutation targets detected on table '{m1.table}': "
                            f"multiple concurrent branches ({m1.operation} and {m2.operation}) "
                            f"target identical row criteria ({p1}). In PostgreSQL, modifying the same row "
                            f"more than once in a single statement is prohibited."
                        )
                        if should_reject:
                            report.validation_errors.append(err_msg)
                            report.is_safe_to_proceed = False
                            report.risk_assessment = "blocked"
                        else:
                            report.potential_side_effects.append(f"WARNING: {err_msg}")
                            report.risk_assessment = "high"
                        continue

                    # 3. Check if provably disjoint
                    has_joins = bool(m1.from_clause or m1.joins or m2.from_clause or m2.joins)
                    if has_joins:
                        is_disjoint, disjoint_reason = False, "Mutation uses FROM/JOIN clauses which depend on dynamic relational state"
                    else:
                        is_disjoint, disjoint_reason = self.prove_predicates_disjoint(p1, p2)

                    if is_disjoint:
                        report.overlap_status = OverlapStatus.PROVABLY_DISJOINT.value
                        report.overlap_reason = f"Provably disjoint predicates: {disjoint_reason}"
                        report.has_overlapping_mutations = False
                        report.potential_side_effects.append(
                            f"Multiple CTE branches modify '{m1.table}' ({m1.operation} and {m2.operation}), "
                            f"provably disjoint: {disjoint_reason}."
                        )
                        continue

                    # 4. Not provably disjoint -> check live database
                    overlap_query = f"SELECT count(*) AS overlap_count FROM {m1.table} WHERE ({p1}) AND ({p2})"
                    try:
                        overlap_res = connector.execute(overlap_query, timeout=10)
                        if overlap_res.error:
                            report.overlap_status = OverlapStatus.UNKNOWN.value
                            report.overlap_reason = f"Could not verify dynamic overlap query on '{m1.table}': {overlap_res.error}"
                            report.has_overlapping_mutations = True
                            if should_block_unknown:
                                report.validation_errors.append(
                                    f"Uncertain CTE mutation overlap on '{m1.table}': {report.overlap_reason}. Execution blocked."
                                )
                                report.is_safe_to_proceed = False
                                report.risk_assessment = "blocked"
                            else:
                                report.potential_side_effects.append(
                                    f"CAUTION (Overlap UNKNOWN): {report.overlap_reason}. Explicit confirmation required."
                                )
                                report.risk_assessment = "high"
                            continue

                        overlap_count = 0
                        if overlap_res.rows:
                            first_row = overlap_res.rows[0]
                            overlap_count = int(next(iter(first_row.values())) if first_row else 0)

                        if overlap_count > 0:
                            report.overlap_status = OverlapStatus.CONFIRMED_OVERLAP.value
                            report.overlap_reason = f"Confirmed {overlap_count} overlapping row(s) in database matching both branches."
                            report.has_overlapping_mutations = True
                            report.overlapping_mutation_details.append({
                                "table": m1.table,
                                "operations": [m1.operation, m2.operation],
                                "overlap_count": overlap_count,
                                "predicates": [p1, p2],
                            })
                            err_msg = (
                                f"Conflicting CTE mutation targets detected on table '{m1.table}': "
                                f"{overlap_count} row(s) would be modified multiple times across concurrent branches "
                                f"({m1.operation} and {m2.operation}). In PostgreSQL, modifying the same row more than "
                                f"once in a single statement is prohibited."
                            )
                            if should_reject:
                                report.validation_errors.append(err_msg)
                                report.is_safe_to_proceed = False
                                report.risk_assessment = "blocked"
                            else:
                                report.potential_side_effects.append(f"WARNING: {err_msg}")
                                report.risk_assessment = "high"
                        else:
                            # 0 rows observed in database snapshot, BUT predicates are NOT provably disjoint!
                            report.overlap_status = OverlapStatus.UNKNOWN.value
                            report.overlap_reason = (
                                f"Predicates on '{m1.table}' cannot be statically proven disjoint ({disjoint_reason}). "
                                f"While 0 overlapping rows were observed in the current database snapshot, "
                                f"disjointness cannot be guaranteed across all states due to dynamic/complex conditions."
                            )
                            report.has_overlapping_mutations = True
                            if should_block_unknown:
                                report.validation_errors.append(
                                    f"Uncertain CTE mutation overlap on table '{m1.table}': {report.overlap_reason}. Execution blocked."
                                )
                                report.is_safe_to_proceed = False
                                report.risk_assessment = "blocked"
                            else:
                                report.potential_side_effects.append(
                                    f"CAUTION (Overlap UNKNOWN): {report.overlap_reason}. Human approval required before execution."
                                )
                                report.risk_assessment = "high"
                    except Exception as exc:
                        report.overlap_status = OverlapStatus.UNKNOWN.value
                        report.overlap_reason = f"Dynamic overlap query failed on '{m1.table}': {exc}"
                        report.has_overlapping_mutations = True
                        if should_block_unknown:
                            report.validation_errors.append(
                                f"Uncertain CTE mutation overlap on '{m1.table}': {report.overlap_reason}. Execution blocked."
                            )
                            report.is_safe_to_proceed = False
                            report.risk_assessment = "blocked"
                        else:
                            report.potential_side_effects.append(
                                f"CAUTION (Overlap UNKNOWN): {report.overlap_reason}. Human approval required before execution."
                            )
                            report.risk_assessment = "high"

        # Risk assessment
        has_delete = any(m.operation == "DELETE" for m in modifying_mutations)
        if report.validation_errors:
            report.is_safe_to_proceed = False
            report.risk_assessment = "blocked"
        elif report.dependent_records or report.affected_count > 1 or has_delete:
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
        target_table: str | None = None,
        operation: str | None = None,
    ) -> None:
        """Inspect schema relationships and child tables referencing target records."""
        table_name = target_table or report.target_table
        op = operation or report.operation
        bare_target = table_name.split(".")[-1].strip('"').lower()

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
        if op == "DELETE" and incoming_rels and report.affected_records:
            for rel in incoming_rels:
                to_field = rel.to_field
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

    def _build_update_verification_query(self, m: MutationTarget) -> str:
        """Build targeted SELECT query verifying updated column values against live table state."""
        set_cols = {col.strip('"').lower() for col in m.set_clauses.keys()}
        set_cols.update(col.split(".")[-1] for col in list(set_cols))
        retained_conds = []

        from_parts = [m.table]
        if m.from_clause:
            from_parts.append(m.from_clause)
        from_expr = ", ".join(from_parts)
        if m.joins:
            from_expr += " " + " ".join(m.joins)

        if m.where_clause:
            try:
                dummy_sql = f"SELECT * FROM {from_expr} {m.where_clause}"
                parsed = sqlglot.parse_one(dummy_sql, read=self._dialect)
                where_node = parsed.find(exp.Where)

                def get_conditions(node: exp.Expression | None) -> list[exp.Expression]:
                    if not node:
                        return []
                    if isinstance(node, exp.Where):
                        return get_conditions(node.this)
                    if isinstance(node, exp.And):
                        return get_conditions(node.this) + get_conditions(node.expression)
                    return [node]

                for cond in get_conditions(where_node):
                    if isinstance(cond, exp.EQ):
                        col_name = cond.this.sql(dialect=self._dialect).strip('"').lower()
                        bare_col_name = col_name.split(".")[-1]
                        if col_name in set_cols or bare_col_name in set_cols:
                            continue
                    retained_conds.append(cond.sql(dialect=self._dialect))
            except Exception:
                clean_where = m.where_clause
                if clean_where.upper().startswith("WHERE "):
                    clean_where = clean_where[6:]
                retained_conds.append(clean_where)

        for col, val in m.set_clauses.items():
            col_bare = col.strip('"').lower().split(".")[-1]
            if col_bare not in val.lower():
                retained_conds.append(f"{col} = {val}")

        where_expr = " AND ".join(retained_conds) if retained_conds else "1=1"
        return f"SELECT count(*) AS verified_count FROM {from_expr} WHERE {where_expr}"

    @staticmethod
    def _extract_count(res: Any) -> int:
        """Safely extract count value from a query result."""
        if not res or not hasattr(res, "rows") or not res.rows:
            return 0
        try:
            first_row = res.rows[0]
            if isinstance(first_row, dict):
                first_val = next(iter(first_row.values()), 0)
                return int(first_val)
            if isinstance(first_row, (list, tuple)):
                return int(first_row[0])
            return int(first_row)
        except (ValueError, TypeError, StopIteration, IndexError, AttributeError):
            return 0

    def verify_execution(
        self,
        connector: DatabaseConnector,
        sql: str,
        pre_report: SafetyImpactReport | None = None,
        execution_result: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Post-execution verification using targeted state verification across modified tables."""
        if not execution_result or execution_result.get("status") != "success":
            return {
                "verified": False,
                "status": "failed",
                "error": (execution_result or {}).get("error", "Execution failed"),
                "diagnosis": "Database returned an error during execution. No subsequent actions attempted.",
            }

        mutations = self.extract_mutations(sql)

        # Fallback to driver row-count logic if SQL could not be parsed into mutations (e.g. mock test query)
        if not mutations:
            rows_affected = execution_result.get("rows_affected", 0)
            expected = pre_report.affected_count if pre_report else rows_affected
            op = pre_report.operation if pre_report else "UNKNOWN"
            target_table = pre_report.target_table if pre_report else ""

            verification = {
                "verified": True,
                "status": "success",
                "expected_affected": expected,
                "actual_affected": rows_affected,
                "operation": op,
                "target_table": target_table,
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
            if pre_report and pre_report.operation == "DELETE" and pre_report.target_table and pre_report.where_clause:
                try:
                    check_query = f"SELECT count(*) AS remaining FROM {pre_report.target_table} {pre_report.where_clause}"
                    check_res = connector.execute(check_query, timeout=5)
                    remaining = self._extract_count(check_res)
                    if remaining != 0:
                        verification["verified"] = False
                        verification["status"] = "incomplete"
                        verification["diagnosis"] = f"Verification check found {remaining} record(s) still remaining after delete."
                        return verification
                except Exception as exc:
                    logger.warning("Post-execution verification query failed: %s", exc)

            verification["diagnosis"] = (
                f"Successfully verified: {rows_affected} record(s) were correctly {op.lower()}d."
            )
            return verification

        # State-based verification across all mutation targets (UPDATE, INSERT, DELETE, CTEs)
        verified_tables: dict[str, dict[str, Any]] = {}
        total_verified_count = 0
        all_verified = True
        failure_reasons: list[str] = []

        for idx, m in enumerate(mutations):
            table = m.table
            branch_key = f"{table} ({m.operation.lower()} #{idx+1})"
            branch_record: dict[str, Any] = {}

            if m.operation == "UPDATE":
                verify_query = self._build_update_verification_query(m)
                try:
                    res = connector.execute(verify_query, timeout=5)
                    cnt = self._extract_count(res)
                    if cnt > 0:
                        branch_record = {
                            "operation": "UPDATE",
                            "verified": True,
                            "count": cnt,
                            "query": verify_query,
                        }
                        total_verified_count += cnt
                    else:
                        all_verified = False
                        branch_record = {
                            "operation": "UPDATE",
                            "verified": False,
                            "count": 0,
                            "query": verify_query,
                        }
                        failure_reasons.append(
                            f"State verification failed for UPDATE on '{table}': no records found matching updated state."
                        )
                except Exception as exc:
                    logger.warning("State verification query failed for UPDATE on '%s': %s", table, exc)
                    all_verified = False
                    failure_reasons.append(f"State verification query error on '{table}': {exc}")
                    branch_record = {
                        "operation": "UPDATE",
                        "verified": False,
                        "count": 0,
                        "query": verify_query,
                    }

            elif m.operation == "INSERT":
                insert_verified_count = 0
                insert_failed = False
                verify_query = ""

                if m.values:
                    # Values-based insert
                    for row_vals in m.values:
                        if m.columns and len(m.columns) == len(row_vals):
                            conds = [f"{c} = {v}" for c, v in zip(m.columns, row_vals)]
                            verify_query = f"SELECT count(*) AS verified_count FROM {table} WHERE {' AND '.join(conds)}"
                        else:
                            verify_query = f"SELECT count(*) AS verified_count FROM {table}"

                        try:
                            res = connector.execute(verify_query, timeout=5)
                            cnt = self._extract_count(res)
                            if cnt > 0:
                                insert_verified_count += cnt
                            else:
                                insert_failed = True
                                failure_reasons.append(
                                    f"State verification failed for INSERT on '{table}': inserted record not found."
                                )
                        except Exception as exc:
                            logger.warning("State verification query failed for INSERT on '%s': %s", table, exc)
                            insert_failed = True
                            failure_reasons.append(f"State verification query error on '{table}': {exc}")

                elif m.select_conditions:
                    # Inferred conditions from INSERT ... SELECT projection and CTE references
                    verify_query = f"SELECT count(*) AS verified_count FROM {table} WHERE {' AND '.join(m.select_conditions)}"
                    try:
                        res = connector.execute(verify_query, timeout=5)
                        cnt = self._extract_count(res)
                        if cnt > 0:
                            insert_verified_count = cnt
                        else:
                            insert_failed = True
                            failure_reasons.append(
                                f"State verification failed for INSERT on '{table}': inserted record not found matching criteria."
                            )
                    except Exception as exc:
                        logger.warning("State verification query failed for INSERT on '%s': %s", table, exc)
                        insert_failed = True
                        failure_reasons.append(f"State verification query error on '{table}': {exc}")

                else:
                    # Computed or bulk INSERT ... SELECT with no extractable literal filters.
                    # Guard against unconstrained full-table scan by verifying driver reported rows affected > 0.
                    driver_affected = execution_result.get("rows_affected", 0)
                    if driver_affected > 0:
                        insert_verified_count = driver_affected
                        verify_query = f"(driver execution confirmation for dynamic INSERT on {table})"
                    else:
                        insert_failed = True
                        failure_reasons.append(
                            f"State verification failed for INSERT on '{table}': statement affected 0 rows."
                        )

                if not insert_failed and insert_verified_count > 0:
                    branch_record = {
                        "operation": "INSERT",
                        "verified": True,
                        "count": insert_verified_count,
                        "query": verify_query,
                    }
                    total_verified_count += insert_verified_count
                else:
                    all_verified = False
                    branch_record = {
                        "operation": "INSERT",
                        "verified": False,
                        "count": insert_verified_count,
                        "query": verify_query,
                    }

            elif m.operation == "DELETE":
                verify_query = (
                    f"SELECT count(*) AS remaining FROM {table} {m.where_clause}"
                    if m.where_clause
                    else f"SELECT count(*) AS remaining FROM {table}"
                )
                try:
                    res = connector.execute(verify_query, timeout=5)
                    remaining = self._extract_count(res)
                    if remaining == 0:
                        del_count = (
                            pre_report.affected_count
                            if (pre_report and pre_report.affected_count > 0)
                            else execution_result.get("rows_affected", 1)
                        )
                        branch_record = {
                            "operation": "DELETE",
                            "verified": True,
                            "count": del_count,
                            "query": verify_query,
                        }
                        total_verified_count += del_count
                    else:
                        all_verified = False
                        branch_record = {
                            "operation": "DELETE",
                            "verified": False,
                            "count": 0,
                            "remaining": remaining,
                            "query": verify_query,
                        }
                        failure_reasons.append(
                            f"Verification check found {remaining} record(s) still remaining in '{table}' after DELETE."
                        )
                except Exception as exc:
                    logger.warning("State verification query failed for DELETE on '%s': %s", table, exc)
                    all_verified = False
                    failure_reasons.append(f"State verification query error on '{table}': {exc}")
                    branch_record = {
                        "operation": "DELETE",
                        "verified": False,
                        "count": 0,
                        "query": verify_query,
                    }

            # Store in verified_tables avoiding collision when multiple mutations modify the same table
            if table not in verified_tables:
                verified_tables[table] = dict(branch_record)
            else:
                verified_tables[branch_key] = branch_record
                verified_tables[table]["count"] += branch_record.get("count", 0)
                verified_tables[table]["verified"] = (
                    verified_tables[table]["verified"] and branch_record.get("verified", False)
                )

        # Compute labels and expected counts
        ops = list(dict.fromkeys(m.operation for m in mutations))
        op_label = ops[0] if len(ops) == 1 else "CTE"
        target_table_label = ", ".join(dict.fromkeys(m.table for m in mutations))

        expected_affected = (
            pre_report.affected_count
            if (pre_report and pre_report.affected_count > 0)
            else max(total_verified_count, execution_result.get("rows_affected", 0))
        )

        if all_verified and total_verified_count > 0:
            if len(verified_tables) > 1 or len(mutations) > 1:
                diag = (
                    f"Successfully verified database state across {len(mutations)} mutation branch(es) "
                    f"on {len(verified_tables)} table(s) ({', '.join(verified_tables.keys())}): {total_verified_count} record(s) confirmed."
                )
            else:
                diag = (
                    f"Successfully verified: {total_verified_count} record(s) were correctly {op_label.lower()}d "
                    f"and confirmed in database state."
                )

            return {
                "verified": True,
                "status": "success",
                "expected_affected": expected_affected,
                "actual_affected": total_verified_count,
                "operation": op_label,
                "target_table": target_table_label,
                "verified_tables": verified_tables,
                "diagnosis": diag,
            }
        else:
            diag = (
                "; ".join(failure_reasons)
                if failure_reasons
                else "Database state does not reflect expected mutations."
            )
            return {
                "verified": False,
                "status": "unverified",
                "expected_affected": expected_affected,
                "actual_affected": total_verified_count,
                "operation": op_label,
                "target_table": target_table_label,
                "verified_tables": verified_tables,
                "diagnosis": diag,
            }

    @staticmethod
    def _strip_where(clause: str) -> str:
        s = clause.strip()
        if s.upper().startswith("WHERE "):
            return s[6:].strip()
        return s
