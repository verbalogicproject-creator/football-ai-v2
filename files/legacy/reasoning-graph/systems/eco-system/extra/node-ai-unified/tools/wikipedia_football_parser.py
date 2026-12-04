#!/usr/bin/env python3
"""
Wikipedia Football Parser - Trained on Manchester United examples

Extracts structured data from Wikipedia football pages for KG ingestion.
Built using Memory Log Method: learned patterns from text+image training pairs.

Patterns learned from /storage/emulated/0/Download/Manchester/parser/:
- Club infobox (Full name, Nickname, Founded, Ground, Capacity, Owner, Manager)
- Match infobox (Event, Date, Venue, Score, Referee, Attendance)
- Person infobox (Birth, Position, Career table)
- Player appearances table
- Honours list (hierarchical)
- Records section

Insights applied:
- #984: Entity-type detection BEFORE field extraction
- #985: Honours hierarchy maps to KG structure
- #986: Hyperlink detection to preserve semantic relationships
"""

import re
import json
from typing import Dict, List, Any, Optional, Tuple
from pathlib import Path
from dataclasses import dataclass, asdict
from enum import Enum


class EntityType(Enum):
    """Wikipedia page entity types - detected before extraction."""
    CLUB = "club"
    MATCH = "match"
    PERSON = "person"
    LIST = "list"  # Honours, records
    UNKNOWN = "unknown"


@dataclass
class InfoboxField:
    """Single field from an infobox."""
    key: str
    value: str
    raw: str


@dataclass
class CareerEntry:
    """Player/manager career entry."""
    years: str
    team: str
    appearances: Optional[int] = None
    goals: Optional[int] = None


@dataclass
class PlayerStats:
    """Player appearance statistics."""
    name: str
    nationality: str
    position: str
    career_span: str
    starts: int
    subs: int
    total: int
    goals: int
    reference: str


@dataclass
class Trophy:
    """Trophy/honour entry."""
    competition: str
    count: int
    years: List[str]
    category: str  # Domestic/European/Worldwide


@dataclass
class MatchResult:
    """Match result extraction."""
    home_team: str
    away_team: str
    home_score: int
    away_score: int
    date: str
    venue: str
    competition: str
    attendance: Optional[int] = None


class WikipediaFootballParser:
    """
    Parser trained on Manchester United Wikipedia examples.

    Design principle (Insight #987): Memory Log Method applied to parsing.
    Instead of writing rules from scratch, patterns learned from examples.
    """

    def __init__(self):
        # Entity type detection patterns
        self.entity_patterns = {
            EntityType.CLUB: [
                r'Football Club',
                r'Founded\s+\d{4}',
                r'Ground\s+\w+',
                r'Premier League|La Liga|Bundesliga|Serie A',
            ],
            EntityType.MATCH: [
                r'\d+[–-]\d+',  # Score pattern
                r'Referee\s+\w+',
                r'Attendance\s+[\d,]+',
                r'Man of the Match',
            ],
            EntityType.PERSON: [
                r'born\s+\d+\s+\w+\s+\d{4}',
                r'Playing career',
                r'Managerial career',
                r'Position\s+Forward|Midfielder|Defender|Goalkeeper',
            ],
            EntityType.LIST: [
                r'Honours|Trophies|Records',
                r'FA Cup:\s*\d+',
                r'League titles?:\s*\d+',
            ],
        }

        # Infobox field patterns (learned from training data)
        self.club_infobox_fields = [
            'Full name', 'Nickname', 'Short name', 'Founded',
            'Ground', 'Capacity', 'Owner', 'Co-chairmen',
            'Chairman', 'Manager', 'Head coach', 'League'
        ]

        self.match_infobox_fields = [
            'Event', 'Date', 'Venue', 'Man of the Match',
            'Referee', 'Attendance', 'Weather'
        ]

        self.person_infobox_fields = [
            'Full name', 'Date of birth', 'Place of birth',
            'Position', 'Youth career', 'Senior career',
            'International career', 'Managerial career'
        ]

        # Wikilink pattern (Insight #986: preserve semantic relationships)
        self.wikilink_pattern = re.compile(r'\[\[([^\]|]+)(?:\|([^\]]+))?\]\]')

        # Score patterns
        self.score_pattern = re.compile(r'(\d+)\s*[–-]\s*(\d+)')

        # Year patterns - use non-capturing group to get full year
        self.year_pattern = re.compile(r'\b((?:19|20)\d{2})\b')
        self.year_range_pattern = re.compile(r'(\d{4})[–-](\d{2,4})')

        # Career table pattern (from image3.jpg training)
        self.career_pattern = re.compile(
            r'(\d{4}[–-]\d{2,4})\s+([A-Z][a-zA-Z\s]+?)\s+(\d+)\s+\((\d+)\)'
        )

        # Reference pattern
        self.reference_pattern = re.compile(r'\[(\d+)\]')

    def detect_entity_type(self, text: str) -> EntityType:
        """
        Insight #984: Detect entity type BEFORE field extraction.
        Different schemas require different extraction approaches.
        """
        scores = {entity_type: 0 for entity_type in EntityType}

        for entity_type, patterns in self.entity_patterns.items():
            for pattern in patterns:
                if re.search(pattern, text, re.IGNORECASE):
                    scores[entity_type] += 1

        # Get highest scoring type
        best_type = max(scores, key=scores.get)
        if scores[best_type] == 0:
            return EntityType.UNKNOWN
        return best_type

    def extract_wikilinks(self, text: str) -> List[Dict[str, str]]:
        """
        Insight #986: Preserve semantic relationships from hyperlinks.
        [[Target|Display]] -> {target: "Target", display: "Display"}
        """
        links = []
        for match in self.wikilink_pattern.finditer(text):
            target = match.group(1)
            display = match.group(2) if match.group(2) else target
            links.append({
                'target': target,
                'display': display,
                'position': match.start()
            })
        return links

    def extract_infobox(self, text: str, entity_type: EntityType) -> Dict[str, str]:
        """Extract infobox fields based on entity type."""
        infobox = {}

        if entity_type == EntityType.CLUB:
            fields = self.club_infobox_fields
        elif entity_type == EntityType.MATCH:
            fields = self.match_infobox_fields
        elif entity_type == EntityType.PERSON:
            fields = self.person_infobox_fields
        else:
            fields = self.club_infobox_fields + self.match_infobox_fields

        for field in fields:
            # Pattern: "Field Name Value" or "Field Name: Value"
            pattern = rf'{field}\s*:?\s*([^\n]+)'
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                value = match.group(1).strip()
                # Clean up reference markers
                value = self.reference_pattern.sub('', value).strip()
                infobox[field.lower().replace(' ', '_')] = value

        return infobox

    def extract_score(self, text: str) -> Optional[Tuple[int, int]]:
        """Extract match score."""
        match = self.score_pattern.search(text)
        if match:
            return (int(match.group(1)), int(match.group(2)))
        return None

    def extract_career_table(self, text: str) -> List[CareerEntry]:
        """
        Extract career entries from biography pages.
        Pattern learned from image3.jpg: "YYYY-YYYY Team Apps (Goals)"
        """
        careers = []

        for match in self.career_pattern.finditer(text):
            careers.append(CareerEntry(
                years=match.group(1),
                team=match.group(2).strip(),
                appearances=int(match.group(3)),
                goals=int(match.group(4))
            ))

        return careers

    def extract_player_table(self, text: str) -> List[PlayerStats]:
        """
        Extract player appearances table.
        Pattern learned from image2.jpg training data.
        """
        players = []

        # Pattern: Name | Nationality | Position | Career | Apps | Goals | Ref
        # This is complex due to multi-line entries, so we look for structured blocks

        # Simplified extraction for consistent rows
        row_pattern = re.compile(
            r'([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)\s+'  # Name
            r'(England|Scotland|Wales|Ireland|[A-Z][a-z]+)\s+'  # Nationality
            r'(GK|FB|HB|FW|MF|DF|ST)\s+'  # Position
            r'(\d{4}[–-]?\d{0,4})\s+'  # Career
            r'(\d+)\s+(\d+)\s+(\d+)\s+'  # Apps (starts, subs, total)
            r'(\d+)'  # Goals
        )

        for match in row_pattern.finditer(text):
            players.append(PlayerStats(
                name=match.group(1),
                nationality=match.group(2),
                position=match.group(3),
                career_span=match.group(4),
                starts=int(match.group(5)),
                subs=int(match.group(6)),
                total=int(match.group(7)),
                goals=int(match.group(8)),
                reference=""
            ))

        return players

    def extract_honours(self, text: str) -> List[Trophy]:
        """
        Insight #985: Honours hierarchy maps to KG structure.
        Category > Competition > Years -> Team won Trophy (year)
        """
        trophies = []
        current_category = "Domestic"

        # Category detection
        categories = {
            'Domestic': r'Domestic|League|Cup',
            'European': r'European|UEFA|Champions League',
            'Worldwide': r'Worldwide|FIFA|Intercontinental',
            'Regional': r'Regional|Senior Cup'
        }

        # Trophy pattern: "Competition: count" or "Competition (Level N): count"
        # Handles formats like "FA Cup: 13" and "First Division / Premier League (Level 1): 20"
        trophy_pattern = re.compile(
            r'([A-Za-z][A-Za-z\s/()]+?):\s*(\d+)(?:\s*[–-]\s*\w+)?\s*\n([\d–,\s\n*]+)',
            re.MULTILINE
        )

        for match in trophy_pattern.finditer(text):
            competition = match.group(1).strip()
            count = int(match.group(2))
            years_text = match.group(3)

            # Extract individual years
            years = self.year_pattern.findall(years_text)

            # Determine category from context
            for cat, pattern in categories.items():
                if re.search(pattern, competition, re.IGNORECASE):
                    current_category = cat
                    break

            trophies.append(Trophy(
                competition=competition,
                count=count,
                years=years[:count],  # Limit to stated count
                category=current_category
            ))

        return trophies

    def extract_match_result(self, text: str) -> Optional[MatchResult]:
        """Extract match result from match report page."""
        infobox = self.extract_infobox(text, EntityType.MATCH)
        score = self.extract_score(text)

        if not score:
            return None

        # Try to extract team names from context
        team_pattern = re.compile(
            r'([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)\s+(?:F\.?C\.?)?\s*'
            r'\d+[–-]\d+\s*'
            r'([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)'
        )
        team_match = team_pattern.search(text)

        home_team = team_match.group(1) if team_match else "Unknown"
        away_team = team_match.group(2) if team_match else "Unknown"

        # Extract attendance
        attendance = None
        att_match = re.search(r'Attendance\s*:?\s*([\d,]+)', text)
        if att_match:
            attendance = int(att_match.group(1).replace(',', ''))

        return MatchResult(
            home_team=home_team,
            away_team=away_team,
            home_score=score[0],
            away_score=score[1],
            date=infobox.get('date', ''),
            venue=infobox.get('venue', ''),
            competition=infobox.get('event', ''),
            attendance=attendance
        )

    def parse(self, text: str, source_file: str = "") -> Dict[str, Any]:
        """
        Main parsing entry point.

        Returns structured data suitable for KG ingestion.
        """
        entity_type = self.detect_entity_type(text)

        result = {
            'metadata': {
                'source': source_file,
                'entity_type': entity_type.value,
                'text_length': len(text)
            },
            'wikilinks': self.extract_wikilinks(text),
            'years_mentioned': sorted(list(set(
                self.year_pattern.findall(text)
            )))[:50],
            'references': list(set(self.reference_pattern.findall(text)))
        }

        # Entity-specific extraction
        if entity_type == EntityType.CLUB:
            result['infobox'] = self.extract_infobox(text, entity_type)
            result['honours'] = [asdict(t) for t in self.extract_honours(text)]

        elif entity_type == EntityType.MATCH:
            result['infobox'] = self.extract_infobox(text, entity_type)
            match_result = self.extract_match_result(text)
            if match_result:
                result['match'] = asdict(match_result)

        elif entity_type == EntityType.PERSON:
            result['infobox'] = self.extract_infobox(text, entity_type)
            result['career'] = [asdict(c) for c in self.extract_career_table(text)]

        elif entity_type == EntityType.LIST:
            result['honours'] = [asdict(t) for t in self.extract_honours(text)]
            result['players'] = [asdict(p) for p in self.extract_player_table(text)]

        else:
            # Extract everything we can
            result['infobox'] = self.extract_infobox(text, EntityType.CLUB)
            result['career'] = [asdict(c) for c in self.extract_career_table(text)]
            result['honours'] = [asdict(t) for t in self.extract_honours(text)]

        return result

    def to_kg_nodes_edges(self, parsed: Dict[str, Any]) -> Dict[str, List]:
        """
        Convert parsed data to knowledge graph format.

        Returns nodes and edges for soccer-AI KG ingestion.
        """
        nodes = []
        edges = []

        entity_type = parsed['metadata']['entity_type']

        # Create nodes from wikilinks (preserves semantic relationships - Insight #986)
        for link in parsed.get('wikilinks', []):
            nodes.append({
                'id': f"entity:{link['target'].lower().replace(' ', '_')}",
                'name': link['target'],
                'type': 'entity',
                'source': 'wikipedia',
                'confidence': 0.9
            })

        # Create trophy nodes and relationships
        for trophy in parsed.get('honours', []):
            trophy_id = f"trophy:{trophy['competition'].lower().replace(' ', '_')}"
            nodes.append({
                'id': trophy_id,
                'name': trophy['competition'],
                'type': 'trophy',
                'category': trophy['category'],
                'count': trophy['count']
            })

            # Create "won" edges for each year
            for year in trophy.get('years', []):
                edges.append({
                    'source': 'team:manchester_united',  # Assumes Man Utd context
                    'target': trophy_id,
                    'type': 'won',
                    'year': year,
                    'confidence': 0.95
                })

        # Create player nodes and relationships
        for player in parsed.get('players', []):
            player_id = f"player:{player['name'].lower().replace(' ', '_')}"
            nodes.append({
                'id': player_id,
                'name': player['name'],
                'type': 'player',
                'nationality': player['nationality'],
                'position': player['position'],
                'appearances': player['total'],
                'goals': player['goals']
            })

            edges.append({
                'source': player_id,
                'target': 'team:manchester_united',
                'type': 'played_for',
                'career_span': player['career_span'],
                'confidence': 0.95
            })

        # Create career relationship edges
        for career in parsed.get('career', []):
            team_id = f"team:{career['team'].lower().replace(' ', '_')}"
            edges.append({
                'source': parsed['metadata'].get('source', 'unknown'),
                'target': team_id,
                'type': 'played_for' if career.get('appearances') else 'managed',
                'years': career['years'],
                'appearances': career.get('appearances'),
                'goals': career.get('goals'),
                'confidence': 0.9
            })

        return {'nodes': nodes, 'edges': edges}


def main():
    """CLI interface for the parser."""
    import argparse

    parser = argparse.ArgumentParser(
        description='Wikipedia Football Parser - trained on Manchester United examples'
    )
    parser.add_argument('input_file', help='Text file to parse')
    parser.add_argument('--output', '-o', help='Output JSON file')
    parser.add_argument('--kg', action='store_true', help='Output KG format')
    parser.add_argument('--pretty', action='store_true', help='Pretty print JSON')

    args = parser.parse_args()

    # Read input
    with open(args.input_file, 'r', encoding='utf-8') as f:
        text = f.read()

    # Parse
    wp = WikipediaFootballParser()
    result = wp.parse(text, source_file=args.input_file)

    # Convert to KG format if requested
    if args.kg:
        result = wp.to_kg_nodes_edges(result)

    # Output
    indent = 2 if args.pretty else None
    output = json.dumps(result, indent=indent, ensure_ascii=False)

    if args.output:
        with open(args.output, 'w', encoding='utf-8') as f:
            f.write(output)
        print(f"Saved to {args.output}")
    else:
        print(output)


if __name__ == "__main__":
    main()
