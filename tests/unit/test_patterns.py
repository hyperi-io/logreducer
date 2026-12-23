"""
Unit tests for pattern extraction module
"""

import tracemalloc
from unittest.mock import Mock, patch

import pytest

from logreducer import LogReducer
from logreducer.config import BigDialConfig
from logreducer.memory import BoundedDeduplicator
from logreducer.patterns import FuzzyDeduplicator, LogPattern, PatternExtractor, SevereShapes, is_severe


class TestLogPattern:
    """Test cases for LogPattern dataclass"""

    def test_log_pattern_creation(self):
        """Test LogPattern creation with defaults"""
        pattern = LogPattern(template="User <*> logged in")

        assert pattern.template == "User <*> logged in"
        assert pattern.examples == []
        assert pattern.count == 0
        assert pattern.priority == 0.0
        assert pattern.anomaly_score == 0.0
        assert pattern.metadata == {}

    def test_log_pattern_with_data(self):
        """Test LogPattern creation with data"""
        examples = ["User alice logged in", "User bob logged in"]
        metadata = {"source": "auth.log"}

        pattern = LogPattern(
            template="User <*> logged in",
            examples=examples,
            count=5,
            priority=10.5,
            metadata=metadata,
        )

        assert pattern.template == "User <*> logged in"
        assert pattern.examples == examples
        assert pattern.count == 5
        assert pattern.priority == 10.5
        assert pattern.metadata == metadata


class TestPatternExtractor:
    """Test cases for PatternExtractor"""

    def test_initialization_with_config(self):
        """Test pattern extractor initialization with config"""
        config = BigDialConfig(max_patterns=100, examples_per_pattern=3)

        extractor = PatternExtractor(config)

        assert extractor.config == config
        assert hasattr(extractor, "miner")

    def test_extract_patterns_empty_input(self):
        """Empty input yields no patterns."""
        extractor = PatternExtractor(BigDialConfig())

        assert extractor.extract_patterns([]) == []

    def test_extract_patterns_basic(self):
        """Lines differing in one token merge into one widened pattern."""
        config = BigDialConfig(max_patterns=10, examples_per_pattern=2)
        extractor = PatternExtractor(config)
        lines = ["User alice logged in", "User bob logged in", "User charlie logged in"]

        result = extractor.extract_patterns(lines)

        assert len(result) == 1
        assert result[0].template == "User <*> logged in"
        assert result[0].count == 3
        assert result[0].examples == lines[:2]

    def test_evicted_cluster_keeps_its_first_template(self):
        """A cluster LRU-evicted mid-feed keeps the template it had when first seen."""
        extractor = PatternExtractor(BigDialConfig(max_clusters=1, min_pattern_occurrences=1))
        lines = ["alpha one x", "alpha two x", "beta gamma delta epsilon"]

        result = extractor.extract_patterns(lines)

        templates = {p.template: p.count for p in result}
        # "alpha" was evicted by "beta" before the feed ended, so its widened
        # "alpha <*> x" is never re-read; it keeps the first line's template.
        assert templates == {"alpha one x": 2, "beta gamma delta epsilon": 1}

    def test_filter_by_occurrence(self):
        """Test filtering patterns by minimum occurrence"""
        config = BigDialConfig(min_pattern_occurrences=3)
        extractor = PatternExtractor(config)

        patterns = [
            LogPattern(template="Pattern 1", count=5),
            LogPattern(template="Pattern 2", count=1),  # Should be filtered
            LogPattern(template="Pattern 3", count=10),
        ]

        filtered = extractor._filter_by_occurrence(patterns)

        assert len(filtered) == 2
        assert all(p.count >= 3 for p in filtered)

    def test_calculate_priority(self):
        """Test priority calculation"""
        config = BigDialConfig()
        extractor = PatternExtractor(config)

        patterns = [
            LogPattern(template="INFO: Normal operation", count=10),
            LogPattern(template="ERROR: Something failed", count=5),
            LogPattern(template="CRITICAL: System down", count=2),
        ]

        result = extractor._calculate_priority(patterns)

        # Priorities should be calculated
        for pattern in result:
            assert pattern.priority > 0

        # ERROR and CRITICAL should have higher priority than INFO (considering multipliers)
        error_pattern = next(p for p in result if "ERROR" in p.template)
        critical_pattern = next(p for p in result if "CRITICAL" in p.template)
        info_pattern = next(p for p in result if "INFO" in p.template)

        # CRITICAL should have highest priority (count * 200)
        assert critical_pattern.priority > info_pattern.priority
        # ERROR should have higher priority than INFO (count * 100 vs count * 1)
        assert error_pattern.priority > info_pattern.priority

    def test_initialization_default(self):
        """Test fuzzy deduplicator initialization with defaults"""
        dedup = FuzzyDeduplicator()

        assert dedup.threshold == 0.8
        assert hasattr(dedup, "enabled")

    @patch("logreducer.patterns.MINHASH_AVAILABLE", True)
    def test_initialization_custom_threshold(self):
        """Test fuzzy deduplicator initialization with custom threshold"""
        dedup = FuzzyDeduplicator(threshold=0.9)

        assert dedup.threshold == 0.9

    @patch("logreducer.patterns.MINHASH_AVAILABLE", False)
    def test_minhash_unavailable(self):
        """Test behavior when MinHash is unavailable"""
        dedup = FuzzyDeduplicator()

        assert not dedup.enabled

        # Should still work but return original lines when disabled
        lines = ["Line 1", "Line 1", "Line 2"]
        result = dedup.deduplicate(lines)

        # When disabled, should return original lines
        assert result == lines

    @patch("logreducer.patterns.MINHASH_AVAILABLE", True)
    @patch("logreducer.patterns.MinHashLSH")
    @patch("logreducer.patterns.MinHash")
    def test_deduplicate_lines_with_minhash(self, mock_minhash, mock_lsh):
        """Test deduplication with MinHash enabled"""
        # Mock MinHash
        mock_signature = Mock()
        mock_minhash.return_value = mock_signature

        # Mock LSH
        mock_lsh_instance = Mock()
        mock_lsh_instance.query.return_value = []  # No similar signatures found
        mock_lsh.return_value = mock_lsh_instance

        dedup = FuzzyDeduplicator()
        dedup.enabled = True
        dedup.lsh = mock_lsh_instance

        lines = [
            "User alice logged in from 192.168.1.1",
            "User bob logged in from 192.168.1.2",
            "System error occurred",
        ]

        result = dedup.deduplicate(lines)

        # Should process all lines
        assert len(result) <= len(lines)

    def test_simple_deduplication_fallback(self):
        """Test simple deduplication when MinHash unavailable"""
        with patch("logreducer.patterns.MINHASH_AVAILABLE", False):
            dedup = FuzzyDeduplicator()

            lines = [
                "Duplicate line",
                "Unique line",
                "Duplicate line",  # Exact duplicate
                "Another unique line",
            ]

            result = dedup.deduplicate(lines)

            # When MinHash unavailable, should return original lines unchanged
            assert len(result) == 4
            assert result == lines

    def test_get_statistics(self):
        """Test getting deduplication statistics"""
        dedup = FuzzyDeduplicator()

        lines = ["Line 1", "Line 2", "Line 1", "Line 3"]
        result = dedup.deduplicate(lines)

        # For now, just verify it returns something reasonable
        assert isinstance(result, list)
        assert len(result) <= len(lines)


class TestStreamingAndBounds:
    """Streaming fuzzy dedup and the bounded Drain3 template store."""

    def test_deduplicate_stream_is_a_generator(self):
        import types

        dedup = FuzzyDeduplicator()
        out = dedup.deduplicate_stream(iter(["a b c", "a b c", "x y z"]))
        assert isinstance(out, types.GeneratorType)  # lazy, not a materialised list
        result = list(out)
        if dedup.enabled:
            assert "a b c" in result
            assert "x y z" in result
        else:
            assert result == ["a b c", "a b c", "x y z"]  # passthrough when disabled

    def test_max_clusters_bounds_template_store(self):
        # 50 distinct templates (each twice, to survive the occurrence filter),
        # but the store is capped at 5 -> Drain3 LRU-evicts down to the cap.
        extractor = PatternExtractor(BigDialConfig(max_clusters=5))
        lines = [f"SERVICE{i} started on host node{i} pid={p}" for i in range(50) for p in (1, 2)]
        extractor.extract_patterns(lines)
        assert len(extractor.miner.drain.id_to_cluster) <= 5

    def test_fuzzy_index_holds_at_most_max_entries(self):
        dedup = FuzzyDeduplicator(max_entries=100)
        if not dedup.enabled:
            pytest.skip("datasketch not installed")

        kept = list(dedup.deduplicate_stream(_near_unique_lines(1_000)))

        assert len(kept) == 1_000
        assert len(dedup.lsh.keys) == 100

    def test_near_duplicate_past_the_window_is_admitted_again(self):
        dedup = FuzzyDeduplicator(max_entries=2)
        if not dedup.enabled:
            pytest.skip("datasketch not installed")
        first, second, third = _near_unique_lines(3)

        kept = list(dedup.deduplicate_stream([first, first, second, third, first]))

        assert kept == [first, second, third, first]

    @pytest.mark.parametrize("max_entries", [0, -1])
    def test_fuzzy_window_must_hold_one_entry(self, max_entries):
        with pytest.raises(ValueError, match="max_entries"):
            FuzzyDeduplicator(max_entries=max_entries)


def _near_unique_lines(count: int):
    """``count`` lines that share no word, so no two are near-duplicates."""
    return (f"svc{i} req{i * 7} user{i * 13} took{i * 17} path{i * 19} ok{i * 23}" for i in range(count))


def _peak_bytes(run) -> int:
    tracemalloc.start()
    try:
        run()
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def _distinct_templates(count: int):
    """``count`` quiet lines whose first token differs, so each founds its own Drain cluster."""
    return (f"svc{i} request{i * 7919 % 100003} took {i % 977}ms path{i}" for i in range(count))


class TestPeakMemoryDoesNotGrowWithDistinctLines:
    """Ten times the distinct input costs no more memory once the bounds are full."""

    def test_pattern_store_is_bounded_across_cluster_evictions(self):
        def run(count: int) -> None:
            PatternExtractor(BigDialConfig(max_clusters=5, min_pattern_occurrences=1)).extract_patterns(
                _distinct_templates(count)
            )

        assert _peak_bytes(lambda: run(50_000)) < _peak_bytes(lambda: run(5_000)) * 1.5

    def test_fuzzy_index_is_bounded(self):
        if not FuzzyDeduplicator().enabled:
            pytest.skip("datasketch not installed")

        def run(count: int) -> None:
            for _ in FuzzyDeduplicator(max_entries=1_000).deduplicate_stream(_near_unique_lines(count)):
                pass

        assert _peak_bytes(lambda: run(20_000)) < _peak_bytes(lambda: run(2_000)) * 1.5


def _evicting_feed(rounds: int) -> list[str]:
    """Hot lines repeated between bursts of new templates, so their clusters are evicted while they still count."""
    lines = []
    for burst in range(rounds):
        lines.append("INFO heartbeat ok")
        lines.append(f"INFO tick {burst % 4} done")
        lines.extend(f"svc{burst}x{n} started worker{n}" for n in range(6))
        lines.append(f"svc{burst}x0 started worker0")
    return lines


class TestBoundedRankingKeepsTheSameAnswer:
    """The capped result is the prefix of the uncapped one, so bounding the store changes nothing it returns."""

    @pytest.mark.parametrize("window", [8, 1_000])
    @pytest.mark.parametrize("cap", [1, 2, 5, 40])
    @pytest.mark.parametrize("max_clusters", [1, 3, 25])
    def test_capped_is_prefix_of_uncapped(self, cap, max_clusters, window):
        lines = _evicting_feed(60)

        def extract(max_patterns: int) -> list[tuple[str, int]]:
            config = BigDialConfig(max_clusters=max_clusters, max_patterns=max_patterns, dedup_cache_size=window)
            counted = BoundedDeduplicator(window).deduplicate_counted(lines)
            return [(p.template, p.count) for p in PatternExtractor(config).extract_counted_patterns(counted)]

        assert extract(cap) == extract(10**9)[:cap]

    def test_evicted_pattern_that_keeps_counting_still_ranks_first(self):
        config = BigDialConfig(max_clusters=3, max_patterns=1)
        counted = BoundedDeduplicator(1_000).deduplicate_counted(_evicting_feed(60))

        patterns = PatternExtractor(config).extract_counted_patterns(counted)

        assert [(p.template, p.count) for p in patterns] == [("INFO heartbeat ok", 60)]


class TestTypedMasking:
    """Opt-in typed Drain3 masking (config.typed_masking)."""

    IP_LINES = [
        "Accepted connection from 192.168.1.10 port 22",
        "Accepted connection from 10.0.0.7 port 22",
        "Accepted connection from 172.16.31.5 port 22",
    ]
    NUM_LINES = [
        "Task finished in 123 ms",
        "Task finished in 45678 ms",
        "Task finished in 9 ms",
    ]

    def test_default_ip_lines_use_bare_wildcard(self):
        """Off by default: the IP slot is a bare <*>, never a typed mask."""
        extractor = PatternExtractor(BigDialConfig())
        patterns = extractor.extract_patterns(self.IP_LINES)
        assert len(patterns) == 1
        template = patterns[0].template
        assert "<*>" in template
        assert "<IP>" not in template

    def test_template_is_the_final_cluster_template(self):
        """The stored template is the one Drain3 ends on, not the first line seen."""
        extractor = PatternExtractor(BigDialConfig())
        patterns = extractor.extract_patterns(self.IP_LINES)
        clusters = list(extractor.miner.drain.clusters)
        assert len(patterns) == 1
        assert len(clusters) == 1
        assert patterns[0].template == clusters[0].get_template()
        assert patterns[0].template == "Accepted connection from <*> port 22"

    def test_priority_reads_the_final_template(self):
        """The <*> boost counts the widened slot, which the first line lacks."""
        extractor = PatternExtractor(BigDialConfig())
        patterns = extractor.extract_patterns(self.IP_LINES)
        # 3 lines; one <*> slot boosts x1.5; six words boost x1.6.
        assert patterns[0].priority == pytest.approx(3 * 1.5 * 1.6)

    def test_default_configures_no_masking_instructions(self):
        """Off by default: the miner carries zero masking instructions."""
        extractor = PatternExtractor(BigDialConfig())
        assert extractor.miner.config.masking_instructions == ()

    def test_typed_masking_ip(self):
        """IP-bearing lines yield a typed <IP> slot, no bare wildcard."""
        extractor = PatternExtractor(BigDialConfig(typed_masking=True))
        patterns = extractor.extract_patterns(self.IP_LINES)
        assert len(patterns) == 1
        assert "<IP>" in patterns[0].template
        assert "<*>" not in patterns[0].template

    def test_typed_masking_num(self):
        """Number-bearing lines yield a typed <NUM> slot."""
        extractor = PatternExtractor(BigDialConfig(typed_masking=True))
        patterns = extractor.extract_patterns(self.NUM_LINES)
        assert len(patterns) == 1
        assert "<NUM>" in patterns[0].template
        assert "<*>" not in patterns[0].template

    def test_examples_keep_original_unmasked_lines(self):
        """Masking shapes templates only - examples stay the raw lines."""
        extractor = PatternExtractor(BigDialConfig(typed_masking=True))
        patterns = extractor.extract_patterns(self.IP_LINES)
        assert patterns[0].examples == self.IP_LINES

    def test_typed_masking_uuid_mac_ipv6_hex(self):
        """The remaining curated shapes each land as their own typed slot."""
        extractor = PatternExtractor(BigDialConfig(typed_masking=True))
        lines = [
            "session 123e4567-e89b-12d3-a456-426614174000 from aa:bb:cc:dd:ee:01 via fe80::1 commit deadbeefcafe",
            "session 00000000-0000-4000-8000-000000000000 from 00:11:22:33:44:55"
            " via 2001:db8::8a2e:370:7334 commit 0123456789abcdef",
        ]
        patterns = extractor.extract_patterns(lines)
        assert len(patterns) == 1
        template = patterns[0].template
        for slot in ("<UUID>", "<MAC>", "<IPV6>", "<HEX>"):
            assert slot in template

    def test_long_decimal_is_num_not_hex(self):
        """A pure-decimal token is NUM even at hex-plausible length."""
        extractor = PatternExtractor(BigDialConfig(typed_masking=True))
        lines = ["request took 12345678 ns", "request took 987654321 ns"]
        patterns = extractor.extract_patterns(lines)
        assert len(patterns) == 1
        assert "<NUM>" in patterns[0].template
        assert "<HEX>" not in patterns[0].template


ERROR_LINE = "ERROR disk write failed"
INFO_LINE = "INFO worker started"
ODD_LINE = "WARN one odd event"
FATAL_LINE = "FATAL out of memory"
CRITICAL_LINE = "CRITICAL replica lost quorum"

REPEAT_CASES = [
    pytest.param([ERROR_LINE] * 100, {ERROR_LINE: 100}, id="100-identical-errors"),
    pytest.param([INFO_LINE] * 100, {INFO_LINE: 100}, id="100-identical-infos"),
    pytest.param(
        [ERROR_LINE] * 60 + [INFO_LINE] * 30 + [ODD_LINE],
        {ERROR_LINE: 60, INFO_LINE: 30},
        id="mixed-with-a-singleton",
    ),
    pytest.param([ODD_LINE], {}, id="a-warning-seen-once-is-still-dropped"),
    pytest.param([INFO_LINE, ODD_LINE], {}, id="two-non-severe-lines-seen-once-each"),
    pytest.param([FATAL_LINE], {FATAL_LINE: 1}, id="a-lone-fatal-is-kept"),
    pytest.param([CRITICAL_LINE], {CRITICAL_LINE: 1}, id="a-lone-critical-is-kept"),
    pytest.param([ERROR_LINE, INFO_LINE], {ERROR_LINE: 1}, id="a-lone-error-is-kept-and-a-lone-info-is-not"),
]


class TestRepeatsCountTowardsPatterns:
    """Lines exact dedup drops still count towards the pattern their first sighting joined."""

    @pytest.mark.parametrize(("lines", "expected"), REPEAT_CASES)
    def test_pattern_counts_include_dropped_repeats(self, lines, expected):
        extractor = PatternExtractor(BigDialConfig())
        counted = BoundedDeduplicator(1000).deduplicate_counted(lines)

        patterns = extractor.extract_counted_patterns(counted)

        assert {p.examples[0]: p.count for p in patterns} == expected

    @pytest.mark.parametrize("level", ["standard", "enhanced"])
    @pytest.mark.parametrize(("lines", "expected"), REPEAT_CASES)
    def test_reduce_keeps_repeated_lines_and_drops_singletons(self, level, lines, expected):
        assert sorted(LogReducer(level=level).reduce(lines)) == sorted(expected)

    @pytest.mark.parametrize(
        ("lines", "expected"),
        [
            pytest.param(["INFO disk check ok", "INFO  disk check ok"], 2, id="near-duplicate"),
            pytest.param(["INFO disk check ok"] + ["INFO  disk check ok"] * 4, 5, id="repeats-of-a-near-duplicate"),
        ],
    )
    def test_near_duplicates_count_towards_the_pattern_they_matched(self, lines, expected):
        fuzzy = FuzzyDeduplicator(max_entries=1_000)
        if not fuzzy.enabled:
            pytest.skip("datasketch not installed")
        counted = fuzzy.deduplicate_pairs(BoundedDeduplicator(1_000).deduplicate_counted(lines))

        patterns = PatternExtractor(BigDialConfig()).extract_counted_patterns(counted)

        assert [(p.template, p.count) for p in patterns] == [("INFO disk check ok", expected)]

    def test_reduce_keeps_a_pattern_seen_only_as_near_duplicates(self):
        if not FuzzyDeduplicator().enabled:
            pytest.skip("datasketch not installed")

        assert LogReducer(level="enhanced").reduce(["INFO disk check ok", "INFO  disk check ok"]) == [
            "INFO disk check ok"
        ]

    def test_repeat_past_the_dedup_window_counts_as_a_new_sighting(self):
        extractor = PatternExtractor(BigDialConfig())
        lines = [ERROR_LINE, "filler a", "filler b", ERROR_LINE]
        counted = BoundedDeduplicator(2).deduplicate_counted(lines)

        patterns = extractor.extract_counted_patterns(counted)

        assert {p.template: p.count for p in patterns}[ERROR_LINE] == 2


def _spread_lines(count: int) -> list[str]:
    """``count`` lines that share no tokens, spread over many tree leaves (cheap to mine)."""

    def word(n: int) -> str:
        letters = ""
        while True:
            n, rest = divmod(n, 26)
            letters += chr(ord("a") + rest)
            if n == 0:
                return letters
            n -= 1

    lines = []
    serial = 0
    for length in range(2, 80):
        for first in range(101):
            for _ in range(2):
                tokens = [f"lead{word(first)}"] + [word(serial + j) + "x" for j in range(length - 1)]
                serial += length
                lines.append(" ".join(tokens))
                if len(lines) == count:
                    return lines
    raise AssertionError("not enough distinct leaves")


class TestTemplateStoreIsBoundedByDefault:
    def test_default_max_clusters(self):
        assert BigDialConfig().max_clusters == 10_000

    def test_default_config_evicts_beyond_the_bound(self):
        extractor = PatternExtractor(BigDialConfig())

        extractor.extract_patterns(_spread_lines(10_400))

        assert len(extractor.miner.drain.clusters) == 10_000


SHAPE_CASES = [
    pytest.param(
        ["{ts} ERROR disk full", "{ts2} ERROR disk full"], 1, ["2026-11-01T10:00:07Z", "2026-11-01T11:42:59Z"], id="z"
    ),
    pytest.param(
        ["{ts} ERROR disk full", "{ts2} ERROR disk full"],
        1,
        ["2026-11-01 10:00:07,123", "2026-11-01 11:42:59,456"],
        id="space-comma-fraction",
    ),
    pytest.param(
        ["{ts} ERROR disk full", "{ts2} ERROR disk full"],
        1,
        ["2026-11-01T10:00:07+11:00", "2026-11-01T11:42:59-0500"],
        id="offsets",
    ),
    pytest.param(["ERROR E1 failed", "ERROR E2 failed"], 2, ["", ""], id="digits-inside-an-identifier"),
    pytest.param(["ERROR job 17 failed", "ERROR job 9001 failed"], 1, ["", ""], id="standalone-numbers"),
    pytest.param(["INFO disk full", "WARN disk full"], 0, ["", ""], id="not-severe"),
]


@pytest.mark.parametrize(
    ("line", "severe"),
    [
        pytest.param("ERROR disk full", True, id="level-word"),
        pytest.param("2026-01-01 [error] disk full", True, id="lower-case-in-brackets"),
        pytest.param("level=FATAL out of memory", True, id="level-field"),
        pytest.param("CRITICAL: replica lost", True, id="level-with-colon"),
        pytest.param("INFO error_count=0 route=A1", False, id="field-name"),
        pytest.param("INFO no errors in the last hour", False, id="plural"),
        pytest.param("INFO TERRORBIRD sighted", False, id="inside-a-word"),
        pytest.param("10-14 08:07:12.000  1520  1544 E ActivityManager: ANR in com.example", True, id="logcat"),
        pytest.param("2026-10-14 08:07:12.000 u0_a87  1520  1544 F libc: Fatal signal 11", True, id="logcat-year-uid"),
        pytest.param("10-14 08:07:12.000 E/ActivityManager( 1520): ANR in com.example", True, id="logcat-time"),
        pytest.param("F/libc    ( 1520): signal 11", True, id="logcat-brief"),
        pytest.param("10-14 08:07:12.000  1520  1544 W Looper: grade E slow dispatch", False, id="logcat-warning"),
        pytest.param("E1014 08:07:12.000123       1 reflector.go:158] watch failed", True, id="klog"),
        pytest.param("I1014 08:07:12.000123       1 server.go:20] serving", False, id="klog-info"),
        pytest.param("vitamin E 1014 mg dispensed", False, id="letter-in-text"),
        pytest.param("E/W split (12): balanced", False, id="letter-and-slash-in-text"),
        pytest.param("E1014 part shipped", False, id="part-number"),
    ],
)
def test_is_severe_reads_the_level_not_a_substring(line, severe):
    assert is_severe(line) is severe


@pytest.mark.parametrize(("templates", "shapes", "stamps"), SHAPE_CASES)
def test_severe_shapes(templates, shapes, stamps):
    """Stamps, numbers and addresses do not make a shape, identifiers with digits do."""
    lines = [t.format(ts=stamps[0], ts2=stamps[1]) for t in templates]

    tap = SevereShapes()
    for line in lines:
        tap.add(line)

    assert len(tap.lines) == shapes
