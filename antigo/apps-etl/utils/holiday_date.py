from typing import NamedTuple

from duckdb import DuckDBPyConnection

# Para feriados no mesmo dia (nacional é o mais importante)
PRECEDENCE = {"national": 1, "state": 2, "municipal": 3, "none": 99}


class Holiday(NamedTuple):
    """Regra de um feriado (não a data em si).

    rule:
      - 'none'   -> sem regra (apenas o membro 'Dia comum')
      - 'fixed'  -> usa month/day (ex.: 21/04)
      - 'easter' -> usa easter_offset, em dias a partir do domingo de Páscoa
    """

    code: str
    name: str
    rule: str
    month: int | None
    day: int | None
    easter_offset: int | None
    scope: str  # none | national | state | municipal
    holiday_type: str  # none | holiday | optional (ponto facultativo)
    is_partial_day: bool
    valid_from_year: int | None
    valid_to_year: int | None


def _fixed(code, name, month, day, scope, htype="holiday", partial=False, valid_from=None):
    """
    Feriado de data fixa
    """
    return Holiday(code, name, "fixed", month, day, None, scope, htype, partial, valid_from, None)


def _easter(code, name, offset, scope, htype="holiday", partial=False):
    """
    Feriado que depende da páscoa
    """
    return Holiday(code, name, "easter", None, None, offset, scope, htype, partial, None, None)


# A ORDEM IMPORTA
# O primeiro registro será SEMPRE 'Dia comum' (holiday_sk = 1)!!!!
# Novos feriados devem ser ADICIONADOS AO FINAL
HOLIDAYS = [
    Holiday("none", "Dia comum", "none", None, None, None, "none", "none", False, None, None),
    # --- Nacionais fixos ---
    _fixed("confraternizacao_universal", "Confraternização Universal", 1, 1, "national"),
    _fixed("tiradentes", "Tiradentes", 4, 21, "national"),
    _fixed("dia_do_trabalho", "Dia do Trabalho", 5, 1, "national"),
    _fixed("independencia", "Independência do Brasil", 9, 7, "national"),
    _fixed("nossa_senhora_aparecida", "Nossa Senhora Aparecida", 10, 12, "national"),
    _fixed("finados", "Finados", 11, 2, "national"),
    _fixed("proclamacao_republica", "Proclamação da República", 11, 15, "national"),
    # Feriado nacional somente a partir de 2024
    _fixed("consciencia_negra", "Dia da Consciência Negra", 11, 20, "national", valid_from=2024),
    _fixed("natal", "Natal", 12, 25, "national"),
    # --- Nacionais móveis (relativos à Páscoa) ---
    _easter("sexta_feira_santa", "Sexta-feira Santa", -2, "national"),
    # --- Pontos facultativos móveis ---
    _easter("carnaval_segunda", "Carnaval (segunda-feira)", -48, "national", "optional"),
    _easter("carnaval_terca", "Carnaval (terça-feira)", -47, "national", "optional"),
    _easter("quarta_cinzas", "Quarta-feira de Cinzas", -46, "national", "optional", partial=True),
    _easter("corpus_christi", "Corpus Christi", 60, "national", "optional"),
    # --- Pontos facultativos fixos (meio expediente) ---
    _fixed("vespera_natal", "Véspera de Natal", 12, 24, "national", "optional", partial=True),
    _fixed("vespera_ano_novo", "Véspera de Ano-Novo", 12, 31, "national", "optional", partial=True),
    # --- Estadual (SP) ---
    _fixed("revolucao_constitucionalista", "Revolução Constitucionalista de 1932", 7, 9, "state"),
    # --- Municipal (São Carlos) ---
    _fixed("aniversario_sao_carlos", "Aniversário de São Carlos", 11, 4, "municipal"),
]


class HolidayDateProcessor:
    _conn: DuckDBPyConnection

    def __init__(self, conn: DuckDBPyConnection):
        self._conn = conn

    @property
    def sequence_query(self):
        # Gerar ids
        return "CREATE SEQUENCE seq_holiday_ref_sk START 1"

    @property
    def query(self):
        return """
            CREATE TABLE holiday_ref (
                holiday_sk INTEGER PRIMARY KEY DEFAULT nextval('seq_holiday_ref_sk'),
                code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                rule TEXT NOT NULL
                    CHECK (rule IN ('none', 'fixed', 'easter')),
                month SMALLINT CHECK (month BETWEEN 1 AND 12),
                day SMALLINT CHECK (day BETWEEN 1 AND 31),
                easter_offset SMALLINT,
                scope TEXT NOT NULL
                    CHECK (scope IN ('none', 'national', 'state', 'municipal')),
                holiday_type TEXT NOT NULL
                    CHECK (holiday_type IN ('none', 'holiday', 'optional')),
                is_partial_day BOOLEAN NOT NULL DEFAULT FALSE,
                precedence SMALLINT NOT NULL,
                valid_from_year SMALLINT,
                valid_to_year SMALLINT,
                -- month/day/easter_offset devem ser coerentes com a regra
                CHECK (
                    (rule = 'none' AND month IS NULL AND day IS NULL AND easter_offset IS NULL)
                    OR (rule = 'fixed' AND month IS NOT NULL AND day IS NOT NULL
                        AND easter_offset IS NULL)
                    OR (rule = 'easter' AND month IS NULL AND day IS NULL
                        AND easter_offset IS NOT NULL)
                ),
                CHECK (valid_to_year IS NULL OR valid_from_year IS NULL
                       OR valid_to_year >= valid_from_year)
            )
        """

    @property
    def insert_query(self):
        return """
            INSERT INTO holiday_ref (
                code, name, rule, month, day, easter_offset,
                scope, holiday_type, is_partial_day, precedence,
                valid_from_year, valid_to_year
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """

    def execute(self):
        # Valida o primeiro feriado como 'dia comum'
        assert HOLIDAYS[0].code == "none", "O primeiro registro deve ser 'Dia comum'"

        rows = [
            (
                h.code, h.name, h.rule, h.month, h.day, h.easter_offset,
                h.scope, h.holiday_type, h.is_partial_day, PRECEDENCE[h.scope],
                h.valid_from_year, h.valid_to_year,
            )
            for h in HOLIDAYS
        ]

        self._conn.begin()
        try:
            # drop se já existe
            self._conn.execute("DROP TABLE IF EXISTS holiday_ref")
            self._conn.execute("DROP SEQUENCE IF EXISTS seq_holiday_ref_sk")

            # Criar sequence e tabela
            self._conn.execute(self.sequence_query)
            self._conn.execute(self.query)

            # Inserir dados
            self._conn.executemany(self.insert_query, rows)

            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise