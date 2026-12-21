# Research file inventory and review plan

Files: 3; source writes: 0; planned moves: 3

| source | original SHA-256 | bytes | text | folder | recommended path |
|---|---|---:|---|---|---|
| metadata.json | `1e9b7c2058e4d651febb624536bf9b0b84778bbd966346c8eead2fd73405c473` | 454 | extracted | protocols/buffer | protocols/buffer/metadata.json |
| protocol-copy.txt | `fd1410779593e8db2fbb8abea9a77772d30834e415aa6511fcab89e2b391b73b` | 74 | extracted | protocols/buffer | protocols/buffer/Tris-缓冲液配制.txt |
| protocol.txt | `fd1410779593e8db2fbb8abea9a77772d30834e415aa6511fcab89e2b391b73b` | 74 | extracted | protocols/buffer | protocols/buffer/Example-Researcher-2024-Tris-缓冲液配制.txt |

## Duplicate original bytes

```json
[
  {
    "sha256": "fd1410779593e8db2fbb8abea9a77772d30834e415aa6511fcab89e2b391b73b",
    "paths": [
      "protocol-copy.txt",
      "protocol.txt"
    ],
    "policy": "identical original bytes; keep every source, plan review only"
  }
]
```

## Rollback preconditions (validation only)

```json
{
  "schema_version": "library-rollback-plan/v1",
  "mode": "validate_only",
  "status": "ready",
  "operations": [
    {
      "operation_id": "op-fd6c082405c668a3",
      "from": "protocols/buffer/metadata.json",
      "to": "metadata.json",
      "source_sha256": "1e9b7c2058e4d651febb624536bf9b0b84778bbd966346c8eead2fd73405c473",
      "executed": false,
      "status": "ready"
    },
    {
      "operation_id": "op-151280233b23ac56",
      "from": "protocols/buffer/Tris-缓冲液配制.txt",
      "to": "protocol-copy.txt",
      "source_sha256": "fd1410779593e8db2fbb8abea9a77772d30834e415aa6511fcab89e2b391b73b",
      "executed": false,
      "status": "ready"
    },
    {
      "operation_id": "op-65ba8f4491568506",
      "from": "protocols/buffer/Example-Researcher-2024-Tris-缓冲液配制.txt",
      "to": "protocol.txt",
      "source_sha256": "fd1410779593e8db2fbb8abea9a77772d30834e415aa6511fcab89e2b391b73b",
      "executed": false,
      "status": "ready"
    }
  ],
  "blocked": [],
  "executed_moves": 0,
  "limits": [
    "preconditions reflect this inspection only; revalidate immediately before any authorized reversal"
  ]
}
```

## Findings

```json
[
  {
    "rule": "filecare.duplicate_content",
    "severity": "low",
    "count": 1,
    "groups": [
      {
        "sha256": "fd1410779593e8db2fbb8abea9a77772d30834e415aa6511fcab89e2b391b73b",
        "paths": [
          "protocol-copy.txt",
          "protocol.txt"
        ],
        "policy": "identical original bytes; keep every source, plan review only"
      }
    ]
  }
]
```

No source file was moved, renamed, overwritten or deleted.
