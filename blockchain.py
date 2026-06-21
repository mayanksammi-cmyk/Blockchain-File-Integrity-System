#!/usr/bin/env python3
"""
blockchain.py
Custom proof-of-work blockchain used to store file integrity baselines.
Run this file once to create the genesis block.

Ledger file: data/blockchain.json
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
CHAIN_FILE = DATA_DIR / "blockchain.json"


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


class Blockchain:
    def __init__(self, chain_file: Path = CHAIN_FILE, difficulty: int = 4):
        self.chain_file = Path(chain_file)
        self.difficulty = difficulty
        self.chain_file.parent.mkdir(parents=True, exist_ok=True)
        self.chain: List[Dict[str, Any]] = self._load_chain()
        if not self.chain:
            self.chain = [self._create_genesis_block()]
            self._save_chain()

    def _load_chain(self) -> List[Dict[str, Any]]:
        if not self.chain_file.exists():
            return []
        try:
            with self.chain_file.open("r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _save_chain(self) -> None:
        tmp = self.chain_file.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(self.chain, f, indent=2, ensure_ascii=False)
        tmp.replace(self.chain_file)

    def _block_payload(self, block: Dict[str, Any]) -> Dict[str, Any]:
        # Only the canonical fields are used to generate the block hash.
        return {
            "index": block["index"],
            "timestamp": block["timestamp"],
            "file_path": block["file_path"],
            "file_hash": block["file_hash"],
            "previous_hash": block["previous_hash"],
            "nonce": block["nonce"],
            "action": block.get("action", "baseline"),
            "source_root": block.get("source_root", ""),
        }

    def calculate_hash(self, block: Dict[str, Any]) -> str:
        return sha256_text(canonical_json(self._block_payload(block)))

    def _create_genesis_block(self) -> Dict[str, Any]:
        block = {
            "index": 0,
            "timestamp": time.time(),
            "file_path": "GENESIS",
            "file_hash": "0" * 64,
            "previous_hash": "0" * 64,
            "nonce": 0,
            "action": "genesis",
            "source_root": "",
        }
        block["block_hash"] = self.calculate_hash(block)
        return block

    def last_block(self) -> Dict[str, Any]:
        return self.chain[-1]

    def add_block(self, file_path: str, file_hash: str, action: str = "baseline", source_root: str = "") -> Dict[str, Any]:
        previous = self.last_block()
        index = previous["index"] + 1
        timestamp = time.time()
        nonce = 0
        prefix = "0" * self.difficulty

        candidate = {
            "index": index,
            "timestamp": timestamp,
            "file_path": file_path,
            "file_hash": file_hash,
            "previous_hash": previous["block_hash"],
            "nonce": nonce,
            "action": action,
            "source_root": source_root,
        }

        while True:
            candidate["nonce"] = nonce
            block_hash = self.calculate_hash(candidate)
            if block_hash.startswith(prefix):
                candidate["block_hash"] = block_hash
                self.chain.append(candidate.copy())
                self._save_chain()
                return candidate.copy()
            nonce += 1

    def is_valid(self) -> tuple[bool, str]:
        if not self.chain:
            return False, "Empty chain"
        if self.chain[0].get("action") != "genesis":
            return False, "Genesis block missing"
        if self.calculate_hash(self.chain[0]) != self.chain[0].get("block_hash"):
            return False, "Genesis hash invalid"

        prefix = "0" * self.difficulty
        for i in range(1, len(self.chain)):
            current = self.chain[i]
            previous = self.chain[i - 1]
            if current.get("previous_hash") != previous.get("block_hash"):
                return False, f"Broken link at block {current.get('index')}"
            if self.calculate_hash(current) != current.get("block_hash"):
                return False, f"Invalid hash at block {current.get('index')}"
            if not str(current.get("block_hash", "")).startswith(prefix):
                return False, f"Proof-of-work missing at block {current.get('index')}"
        return True, "Blockchain valid"

    def get_blocks_for_path(self, file_path: str) -> List[Dict[str, Any]]:
        return [b for b in self.chain if b.get("file_path") == file_path]

    def latest_block_for_path(self, file_path: str) -> Optional[Dict[str, Any]]:
        for block in reversed(self.chain):
            if block.get("file_path") == file_path:
                return block
        return None

    def export_csv(self, csv_path: Path) -> None:
        import csv
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["index", "timestamp", "file_path", "file_hash", "previous_hash", "nonce", "block_hash", "action", "source_root"])
            for block in self.chain:
                writer.writerow([
                    block.get("index"),
                    block.get("timestamp"),
                    block.get("file_path"),
                    block.get("file_hash"),
                    block.get("previous_hash"),
                    block.get("nonce"),
                    block.get("block_hash"),
                    block.get("action"),
                    block.get("source_root"),
                ])


def main() -> int:
    bc = Blockchain()
    valid, msg = bc.is_valid()
    print(f"Ledger file: {bc.chain_file}")
    print(f"Blocks: {len(bc.chain)}")
    print(f"Validation: {msg}")
    return 0 if valid else 1


if __name__ == "__main__":
    raise SystemExit(main())
