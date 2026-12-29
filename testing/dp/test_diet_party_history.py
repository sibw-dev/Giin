# -*- coding: utf-8 -*-
"""Unit tests for base_diet_member_party_history schema, diff tracking, and stable ID preservation."""

import os
import sqlite3
import tempfile
import unittest

import scraper
from pipeline.diet_members_db import (
    load_diet_member_party_history,
    load_diet_members_from_db,
    seed_initial_party_history_if_missing,
    upsert_diet_members,
)


class TestDietPartyHistory(unittest.TestCase):
    def test_baseline_seeding_change_tracking_and_idempotency(self):
        with tempfile.TemporaryDirectory() as td:
            db_path = os.path.join(td, "base.db")
            conn = sqlite3.connect(db_path)
            try:
                initial_members = [
                    {
                        "id": "001",
                        "name": "逢沢 一郎",
                        "house": "衆議院",
                        "party": "自民",
                        "profile_url": "https://www.shugiin.go.jp/001.html",
                    },
                    {
                        "id": "020",
                        "name": "有田 芳生",
                        "house": "衆議院",
                        "party": "中道",
                        "profile_url": "https://www.shugiin.go.jp/020.html",
                    },
                    {
                        "id": "460",
                        "name": "渡辺 孝一",
                        "house": "衆議院",
                        "party": "自民",
                        "profile_url": "https://www.shugiin.go.jp/460.html",
                    },
                ]
                upsert_diet_members(
                    conn,
                    initial_members,
                    last_updated="2026-10-21T21:39:01",
                    recorded_date="2026-10-21",
                    replace_all=True,
                )

                # Before any change, no member should carry party_history in data.js payload
                payload_v1 = load_diet_members_from_db(conn)
                for m in payload_v1["members"]:
                    self.assertNotIn("party_history", m)

                # Seed helper must be idempotent
                self.assertEqual(seed_initial_party_history_if_missing(conn), 0)

                # Update: 020 changes 中道 -> 立憲, 460 retires (vacant)
                updated_members = [
                    initial_members[0],
                    {**initial_members[1], "party": "立憲"},
                ]
                upsert_diet_members(
                    conn,
                    updated_members,
                    last_updated="2026-12-29T12:00:00",
                    recorded_date="2026-12-28",
                    replace_all=True,
                )

                # Re-running the exact same update must not duplicate history rows
                upsert_diet_members(
                    conn,
                    updated_members,
                    last_updated="2026-12-29T12:05:00",
                    recorded_date="2026-12-28",
                    replace_all=True,
                )

                payload_v2 = load_diet_members_from_db(conn)
                by_id = {m["id"]: m for m in payload_v2["members"]}
                self.assertEqual(set(by_id.keys()), {"001", "020"})
                self.assertNotIn("party_history", by_id["001"])
                self.assertEqual(
                    by_id["020"]["party_history"],
                    [
                        {"date": "2026-10-21", "party": "中道", "type": "initial"},
                        {"date": "2026-12-28", "party": "立憲", "from_party": "中道", "type": "change"},
                    ],
                )

                # Retired member's history must remain preserved in DB
                all_hist = load_diet_member_party_history(conn)
                self.assertIn("460", all_hist)
                self.assertEqual(all_hist["460"][0]["party"], "自民")
            finally:
                conn.close()

    def test_wareki_date_parser_and_stable_matching(self):
        self.assertEqual(
            scraper._parse_wareki_date_iso("会派別所属議員数（令和8年12月28日現在）"),
            "2026-12-28",
        )
        self.assertEqual(
            scraper._parse_wareki_date_iso("令和元年5月1日"),
            "2019-05-01",
        )
        existing = [
            {
                "id": "526",
                "name": "鬼木   誠",
                "house": "参議院",
                "profile_url": "https://www.sangiin.go.jp/profile/oniki.htm",
            },
            {
                "id": "103",
                "name": "鬼木 誠",
                "house": "衆議院",
                "profile_url": "https://www.shugiin.go.jp/103.html",
            },
        ]
        by_url, by_hn = scraper._build_existing_member_lookups(existing)
        m_san = scraper._match_existing_member(
            {"house": "参議院", "name": "鬼木 誠", "source_url": "https://www.sangiin.go.jp/other.htm"},
            by_url,
            by_hn,
        )
        self.assertIsNotNone(m_san)
        self.assertEqual(m_san["id"], "526")

        m_shu = scraper._match_existing_member(
            {"house": "衆議院", "name": "鬼木 誠", "source_url": "https://www.shugiin.go.jp/103.html"},
            by_url,
            by_hn,
        )
        self.assertIsNotNone(m_shu)
        self.assertEqual(m_shu["id"], "103")

    def test_sync_core_politicians_marks_former_and_export_summary_excludes(self):
        import json
        from pipeline.base_db import init_base_db_schema
        from pipeline.core_etl import _sync_core_parties, _sync_core_politicians
        from pipeline.core_schema import init_core_schema
        from pipeline.entity_id.registry import register_or_get_entity, sync_clusters_from_entities
        from pipeline.exporters import export_summary_js

        with tempfile.TemporaryDirectory() as td:
            db_path = os.path.join(td, "base.db")
            out_js = os.path.join(td, "seijishikin_summary.js")
            conn = sqlite3.connect(db_path)
            try:
                init_base_db_schema(conn)
                init_core_schema(conn)
                conn.execute("INSERT INTO core_prefectures VALUES ('00', '総務省（全国）', '全国')")
                upsert_diet_members(
                    conn,
                    [
                        {"id": "001", "name": "逢沢 一郎", "house": "衆議院", "party": "自民"},
                        {"id": "460", "name": "渡辺 孝一", "house": "衆議院", "party": "自民"},
                    ],
                    last_updated="2026-10-21T00:00:00",
                    recorded_date="2026-10-21",
                    replace_all=True,
                )
                _sync_core_politicians(conn)
                _sync_core_parties(conn)

                # Attach mock organizations & reports for both 001 and 460
                for dmid, rep_uid, org_name in (
                    ("001", 1, "逢沢一郎後援会"),
                    ("460", 2, "渡辺孝一後援会"),
                ):
                    pol_eid = conn.execute(
                        "SELECT entity_id FROM core_politicians WHERE diet_member_id = ?",
                        (dmid,),
                    ).fetchone()[0]
                    org_eid = register_or_get_entity(
                        conn, entity_type="political_org", canonical_name=org_name, entity_key=org_name, pref_code="00"
                    )
                    conn.execute(
                        "INSERT INTO core_organizations(entity_id, org_name, pref_code, org_category) VALUES (?, ?, '00', 'その他の政治団体')",
                        (org_eid, org_name),
                    )
                    conn.execute(
                        "INSERT INTO core_org_politician_links(org_entity_id, politician_entity_id, fiscal_year, is_primary) VALUES (?, ?, 'R7', 1)",
                        (org_eid, pol_eid),
                    )
                    conn.execute(
                        "INSERT INTO core_reports(report_uid, org_entity_id, fiscal_year, fiscal_year_label, income_current_year, total_expense, verified_status, pdf_url) VALUES (?, ?, 'R7', '令和7年', 1000, 500, 'exact', 'https://example.com/r.pdf')",
                        (rep_uid, org_eid),
                    )
                sync_clusters_from_entities(conn)
                conn.commit()

                # Retire 460 from base_diet_members and re-sync core_politicians
                upsert_diet_members(
                    conn,
                    [{"id": "001", "name": "逢沢 一郎", "house": "衆議院", "party": "自民"}],
                    last_updated="2026-12-29T00:00:00",
                    recorded_date="2026-12-28",
                    replace_all=True,
                )
                _sync_core_politicians(conn)
                conn.commit()

                statuses = dict(
                    conn.execute(
                        "SELECT diet_member_id, incumbency_status FROM core_politicians WHERE diet_member_id != ''"
                    ).fetchall()
                )
                self.assertEqual(statuses["001"], "incumbent")
                self.assertEqual(statuses["460"], "former")
            finally:
                conn.close()

            export_summary_js(db_path, out_js, fiscal_years=("R7",))
            with open(out_js, "r", encoding="utf-8") as f:
                raw = f.read()
            summary = json.loads(raw.split("=", 1)[1].rstrip(";\r\n "))
            self.assertIn("001", summary["by_member_id"])
            self.assertNotIn("460", summary["by_member_id"])


if __name__ == "__main__":
    unittest.main()
