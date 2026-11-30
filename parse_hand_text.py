#!/usr/bin/env python3
"""Parse hand text files (Shift_JIS format) and generate LIN files."""

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

SUITS = "SHDC"
RANKS = "23456789TJQKA"
DECK = {suit + rank for suit in SUITS for rank in RANKS}
DEALER_MAP = {"N": "1", "E": "2", "S": "3", "W": "4"}
VULNERABILITY = {"None": "o", "N-S": "n", "E-W": "e", "Both": "b"}


def clean_cards(value: str) -> str:
    """Clean card notation: remove spaces, convert 10 to T."""
    return value.replace("10", "T").replace(" ", "").strip()


def parse_hand_text(text: str) -> dict[int, dict]:
    """Parse hand text with Bd/Dealer/Vul format."""
    boards = {}
    chunks = re.split(r"(?m)^-{20,}\s*$", text)
    
    for chunk in chunks:
        lines = chunk.strip().split('\n')
        if len(lines) < 10:
            continue
        
        # Extract board number from "Bd.11"
        bd_match = re.search(r"Bd\.(\d+)", lines[0])
        if not bd_match:
            continue
        bd_num = int(bd_match.group(1))
        
        # Extract dealer from "Dealer:S"
        dealer_match = re.search(r"Dealer:([EWNS])", lines[1])
        if not dealer_match:
            continue
        dealer_char = dealer_match.group(1)
        dealer = {"N": "North", "E": "East", "S": "South", "W": "West"}[dealer_char]
        
        # Extract vulnerability from "Vul:None" or "Vul:N-S"
        vul_match = re.search(r"Vul:([A-Za-z\-]+)", lines[2])
        if not vul_match:
            continue
        vul = vul_match.group(1)
        
        # Parse North (spread across lines 0-3)
        north = {}
        # Line 0: Bd.11        S:
        m = re.search(r"S:([A-Z0-9]*)", lines[0])
        if m:
            north['S'] = clean_cards(m.group(1))
        # Line 1: Dealer:S     H:AQ
        m = re.search(r"H:([A-Z0-9]*)", lines[1])
        if m:
            north['H'] = clean_cards(m.group(1))
        # Line 2: Vul:None     D:AKQ1076
        m = re.search(r"D:([A-Z0-9]*)", lines[2])
        if m:
            north['D'] = clean_cards(m.group(1))
        # Line 3:              C:AKJ43
        m = re.search(r"C:([A-Z0-9]*)", lines[3])
        if m:
            north['C'] = clean_cards(m.group(1))
        
        # Parse West, East, South from lines 4-12
        west = {}
        east = {}
        south = {}
        
        for i in range(4, min(len(lines), 9)):
            line = lines[i]
            # Find suit at start of line
            suit_match = re.match(r'\s+([SHDC]):', line)
            if not suit_match:
                continue
            suit = suit_match.group(1)
            
            # Find both occurrences of "suit:"
            colons = [(m.start(), m.end()) for m in re.finditer(re.escape(':'), line)]
            if len(colons) < 2:
                continue
            
            # First occurrence is West
            first_colon_end = colons[0][1]
            after_first = line[first_colon_end:]
            west_match = re.match(r'([A-Z0-9]*)', after_first)
            if west_match:
                west[suit] = clean_cards(west_match.group(1))
            
            # Second occurrence is East
            second_colon_end = colons[1][1]
            after_second = line[second_colon_end:]
            east_match = re.match(r'([A-Z0-9]*)', after_second)
            if east_match:
                east[suit] = clean_cards(east_match.group(1))
        
        # Parse South from lines 8-12
        for i in range(8, min(len(lines), 13)):
            line = lines[i]
            suit_match = re.match(r'\s+([SHDC]):', line)
            if not suit_match:
                continue
            suit = suit_match.group(1)
            cards_match = re.search(rf'{suit}:([A-Z0-9]*)', line)
            if cards_match:
                south[suit] = clean_cards(cards_match.group(1))
        
        # Validate completeness
        if len(north) != 4 or len(west) != 4 or len(east) != 4 or len(south) != 4:
            continue
        
        # Order suits as SHDC for LIN format (each suit is suit+cards)
        north_lin = "".join(s + north.get(s, "") for s in SUITS)
        west_lin = "".join(s + west.get(s, "") for s in SUITS)
        east_lin = "".join(s + east.get(s, "") for s in SUITS)
        south_lin = "".join(s + south.get(s, "") for s in SUITS)
        
        boards[bd_num] = {
            "board": bd_num,
            "dealer": dealer,
            "vulnerability": vul,
            "hands": [south_lin, west_lin, north_lin, east_lin],  # S, W, N, E order
        }
    
    return boards


def validate_board(board: dict) -> list[str]:
    """Validate a board has correct card distribution."""
    hands = board["hands"]
    cards = [
        suit + rank
        for hand in hands
        for suit, ranks in re.findall(r"([SHDC])([2-9TJQKA]*)", hand)
        for rank in ranks
    ]
    reasons = []
    if len(hands) != 4:
        reasons.append(f"4手ではなく{len(hands)}手です")
    if len(cards) != 52:
        reasons.append(f"カードが52枚ではなく{len(cards)}枚です")
    duplicates = sorted(card for card, count in Counter(cards).items() if count > 1)
    missing = sorted(DECK - set(cards))
    if duplicates:
        reasons.append("重複カード: " + ", ".join(duplicates))
    if missing:
        reasons.append("不足カード: " + ", ".join(missing))
    return reasons


def lin_text(board: dict) -> str:
    """Generate LIN format text."""
    vulnerability = VULNERABILITY[board["vulnerability"]]
    number = board["board"]
    # Dealer encoding: N=1, E=2, S=3, W=4
    dealer_char = board["dealer"][0]  # "North" -> "N"
    dealer = DEALER_MAP[dealer_char]
    hands = ",".join(board["hands"])
    return f"pn|South,West,North,East|st||md|{dealer}{hands}|sv|{vulnerability}|rh||ah|Board {number}|\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("text_file", type=Path, help="Hand text file (Shift_JIS)")
    parser.add_argument("--output-dir", type=Path, required=True, help="Output directory for LIN files")
    args = parser.parse_args()
    
    if not args.text_file.exists():
        print(f"Error: {args.text_file} not found", file=sys.stderr)
        return 1
    
    args.output_dir.mkdir(parents=True, exist_ok=True)
    
    # Read text file
    text = args.text_file.read_text(encoding="shift_jis")
    
    # Parse boards
    boards = parse_hand_text(text)
    if not boards:
        print("Error: No boards found in text file", file=sys.stderr)
        return 1
    
    # Validate and generate LIN files
    generated = 0
    errors = []
    for board_num in sorted(boards):
        board = boards[board_num]
        reasons = validate_board(board)
        if not reasons:
            lin_path = args.output_dir / f"#{board_num}.lin"
            lin_path.write_text(lin_text(board), encoding="utf-8")
            generated += 1
            print(f"Generated: #{board_num}.lin")
        else:
            errors.append((board_num, reasons))
            print(f"Error Board #{board_num}: {'; '.join(reasons)}", file=sys.stderr)
    
    print(f"\nGenerated: {generated}/{len(boards)} boards")
    if errors:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
