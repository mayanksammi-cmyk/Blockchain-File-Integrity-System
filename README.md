# Blockchain-Based File Integrity System

A Flask web app for Kali Linux that tracks files or directories, stores SHA-256 baselines in a custom proof-of-work blockchain, and alerts when files are modified.

## Features

- Add or remove files and directories for integrity tracking
- Recursive directory scanning
- SHA-256 hashing
- Custom immutable blockchain stored as JSON
- Proof-of-Work validation
- Integrity verification with tamper detection
- SQLite tracking database
- Verification logs
- Blockchain history view
- CSV export
- Simple single-user login

## Project Structure

```text
blockchain_integrity_system/
├── app.py
├── blockchain.py
├── requirements.txt
├── README.md
├── data/
│   ├── blockchain.json
│   ├── integrity.db
│   └── app.log
├── static/
│   └── style.css
└── templates/
    ├── base.html
    ├── dashboard.html
    ├── history.html
    ├── ledger.html
    └── login.html
```

## Prerequisites

- Python 3
- pip
- git

Kali Linux usually has these installed already.

## Installation

```bash
git clone <your-repo-url>
cd blockchain_integrity_system
pip install -r requirements.txt
```

If you are using this folder directly, just open it and install the dependency:

```bash
pip install -r requirements.txt
```

## Initialization

Create the genesis block and initialize the ledger:

```bash
python3 blockchain.py
```

Start the web app:

```bash
python3 app.py
```

Open in your browser:

```text
http://localhost:5000
```

## Login

Default demo credentials:

- Username: `admin`
- Password: `admin123`

You can change them with environment variables:

```bash
export BIFIS_USER=admin
export BIFIS_PASS='strong-password'
export BIFIS_SECRET='any-random-secret'
```

## Usage

1. Open the dashboard.
2. Add a file path such as:
   - `/etc/passwd`
   - `/var/log/auth.log`
   - `/home/kali/test.txt`
3. Or add a directory path and enable recursive scan.
4. The system computes a SHA-256 baseline and stores it in the blockchain.
5. Click **Verify Now** to compare the current file hash against the baseline.
6. If the file changes, the status becomes **tampered**.
7. Open **View History** to see all blocks for that file.
8. Open **Ledger** to inspect the full blockchain.
9. Click **Export CSV** to download the blockchain ledger.

## How the blockchain works

Each block includes:

- index
- timestamp
- file path
- file hash
- previous hash
- nonce
- block hash
- action
- source root

The system uses Proof-of-Work. A block is only accepted if its hash begins with the configured number of leading zeroes. If anyone changes a stored block, validation fails because the hash and chain links no longer match.

## Notes for an interview demo

- Use a writable test file first, for example:
  ```bash
  echo "hello" > ~/testfile.txt
  ```
- Add it to the dashboard.
- Verify once to show **intact**.
- Change the file:
  ```bash
  echo "tampered" >> ~/testfile.txt
  ```
- Verify again to show **tampered**.

## Troubleshooting

### Blockchain says invalid
Run:

```bash
python3 blockchain.py
```

Then restart the app.

### File not found
Make sure the path is absolute and readable by the current user.

### Permission denied
Some system files like `/etc/shadow` require root access. Use a test file if needed.

## Security note

This is a real local integrity-monitoring system, but for production you would add:
- stronger authentication
- encrypted secrets
- background monitoring
- role-based access control
- signed blockchain checkpoints
- alerting hooks

For an interview demo, this version is functional, self-contained, and easy to show on Kali Linux.
