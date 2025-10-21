"""
IPFS Storage Integration

Provides immutable backup storage for proposals and critical data
using IPFS (InterPlanetary File System).
"""

import requests
import json
from typing import Dict, Optional, Tuple
from pathlib import Path


class IPFSStorage:
    """IPFS storage client for governance data"""

    def __init__(self, api_endpoint: str = "http://127.0.0.1:5001", gateway: str = "https://ipfs.io"):
        """
        Initialize IPFS storage

        Args:
            api_endpoint: IPFS API endpoint (default: local daemon)
            gateway: IPFS gateway for retrieval
        """
        self.api_endpoint = api_endpoint.rstrip('/')
        self.gateway = gateway.rstrip('/')
        self.enabled = False

        # Test connection
        try:
            response = requests.post(
                f"{self.api_endpoint}/api/v0/version",
                timeout=2
            )
            if response.status_code == 200:
                self.enabled = True
                version_data = response.json()
                print(f"  ✓ IPFS daemon connected (version: {version_data.get('Version', 'unknown')})")
            else:
                print(f"  ⚠️  IPFS daemon not available - backup storage disabled")
        except Exception as e:
            print(f"  ⚠️  IPFS daemon not available: {e}")
            print(f"  ℹ️  To enable IPFS backups, install and run: ipfs daemon")

    def pin_json(self, data: Dict) -> Optional[str]:
        """
        Pin JSON data to IPFS

        Args:
            data: Dictionary to store

        Returns:
            IPFS CID (Content Identifier) or None if failed
        """
        if not self.enabled:
            return None

        try:
            # Convert to JSON
            json_str = json.dumps(data, indent=2, sort_keys=True)

            # Add to IPFS
            response = requests.post(
                f"{self.api_endpoint}/api/v0/add",
                files={'file': ('data.json', json_str.encode())},
                params={'pin': 'true'},
                timeout=10
            )

            if response.status_code == 200:
                result = response.json()
                cid = result.get('Hash')
                print(f"  ✓ Pinned to IPFS: {cid}")
                return cid
            else:
                print(f"  ⚠️  IPFS pin failed: {response.text}")
                return None

        except Exception as e:
            print(f"  ⚠️  IPFS pin error: {e}")
            return None

    def retrieve_json(self, cid: str) -> Optional[Dict]:
        """
        Retrieve JSON data from IPFS

        Args:
            cid: IPFS Content Identifier

        Returns:
            Retrieved data or None if failed
        """
        if not self.enabled:
            return None

        try:
            # Try local daemon first
            response = requests.post(
                f"{self.api_endpoint}/api/v0/cat",
                params={'arg': cid},
                timeout=10
            )

            if response.status_code == 200:
                return response.json()

            # Fall back to public gateway
            response = requests.get(
                f"{self.gateway}/ipfs/{cid}",
                timeout=30
            )

            if response.status_code == 200:
                return response.json()

            return None

        except Exception as e:
            print(f"  ⚠️  IPFS retrieve error: {e}")
            return None

    def verify_cid(self, cid: str, expected_data: Dict) -> bool:
        """
        Verify that a CID matches expected data

        Args:
            cid: IPFS Content Identifier
            expected_data: Data we expect to retrieve

        Returns:
            True if data matches
        """
        retrieved = self.retrieve_json(cid)
        if not retrieved:
            return False

        # Compare JSON (order-independent)
        expected_json = json.dumps(expected_data, sort_keys=True)
        retrieved_json = json.dumps(retrieved, sort_keys=True)

        return expected_json == retrieved_json

    def pin_file(self, file_path: str) -> Optional[str]:
        """
        Pin a file to IPFS

        Args:
            file_path: Path to file

        Returns:
            IPFS CID or None if failed
        """
        if not self.enabled:
            return None

        try:
            with open(file_path, 'rb') as f:
                response = requests.post(
                    f"{self.api_endpoint}/api/v0/add",
                    files={'file': f},
                    params={'pin': 'true'},
                    timeout=10
                )

                if response.status_code == 200:
                    result = response.json()
                    cid = result.get('Hash')
                    print(f"  ✓ Pinned file to IPFS: {cid}")
                    return cid

        except Exception as e:
            print(f"  ⚠️  IPFS file pin error: {e}")

        return None

    def list_pins(self) -> list:
        """
        List all pinned content

        Returns:
            List of pinned CIDs
        """
        if not self.enabled:
            return []

        try:
            response = requests.post(
                f"{self.api_endpoint}/api/v0/pin/ls",
                params={'type': 'all'},
                timeout=5
            )

            if response.status_code == 200:
                result = response.json()
                return list(result.get('Keys', {}).keys())

        except Exception as e:
            print(f"  ⚠️  IPFS list pins error: {e}")

        return []
