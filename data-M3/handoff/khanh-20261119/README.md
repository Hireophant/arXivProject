# Nhận dữ liệu M3 từ Khánh

Trạng thái **REVIEW_REQUIRED**. Hai gói thuộc nhánh `codex/m3-khanh-handoff` của repo private. Dùng gói kiểm kê để xem nhanh 20.000 bài và gói corpus để chuẩn bị selection/split và template.

| File trong thư mục này | Kích thước (byte) | SHA-256 |
|---|---:|---|
| [m3-khanh-inventory-20261119.zip](m3-khanh-inventory-20261119.zip) | 180.452 | `7decd0cceab036ae503a5b6c92fd9b74b56448f8e6f382b4cfeaba771aadf2f9` |
| [m3-khanh-handoff-20261119.zip](m3-khanh-handoff-20261119.zip) | 1.332.797.173 | `4fcd41b3dbc5451f07138c1dc9f4e00b818ec2272678c04ef5f751227b858ecc` |

SHA-256 của `common_inventory.csv` trong cả hai gói là `95de12e24b0957bbe000fd04bfd4a916208a0f950a159f236c52a40aab079075`. Snapshot corpus là `30c898493f57759ce87a44686c681cda23a2866a2db699143930f68af727f3b1`.

## Tải hai gói

Chạy trong PowerShell từ thư mục muốn đặt checkout. Dùng tài khoản GitHub có quyền đọc repo và máy có Git LFS. Sau khi clone, `git lfs pull` tải bytes của ZIP lớn vào cùng thư mục với ZIP kiểm kê.

```powershell
git lfs version
$env:GIT_LFS_SKIP_SMUDGE = '1'
git clone --depth 1 --single-branch --branch codex/m3-khanh-handoff https://github.com/Hireophant/arXivProject.git arXiv-M3
Remove-Item Env:GIT_LFS_SKIP_SMUDGE
Set-Location arXiv-M3
git lfs install --local
git lfs pull --include="data-M3/handoff/khanh-20261119/m3-khanh-handoff-20261119.zip" --exclude=""
```

Nếu lần tải đầu bị đứng, dừng lệnh đang chạy và thử lại qua HTTP/1.1.

```powershell
$goDebugBefore = $env:GODEBUG
try {
    $env:GODEBUG = 'http2client=0'
    git -c lfs.activitytimeout=15 -c lfs.transfer.maxretries=1 lfs pull --include="data-M3/handoff/khanh-20261119/m3-khanh-handoff-20261119.zip" --exclude=""
} finally {
    $env:GODEBUG = $goDebugBefore
}
```

## Kiểm tra và giải nén

So sánh kết quả với bảng SHA-256 ở trên trước khi giải nén.

```powershell
$handoff = 'data-M3/handoff/khanh-20261119'
$inventoryZip = Join-Path $handoff 'm3-khanh-inventory-20261119.zip'
$corpusZip = Join-Path $handoff 'm3-khanh-handoff-20261119.zip'
Get-FileHash -Algorithm SHA256 -LiteralPath $inventoryZip, $corpusZip

$input = 'data-M3/workspace/khanh-20261119'
Expand-Archive -LiteralPath $corpusZip -DestinationPath $input
Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $input 'common_inventory.csv')
(Get-Content -Raw -LiteralPath (Join-Path $input 'corpus/manifest.json') | ConvertFrom-Json).snapshot_id
```

- Gói kiểm kê giải nén ra `common_inventory.csv` và `common_inventory_summary.md`.
- Gói corpus chứa hai file trên, `HANDOFF.md` và `corpus/`. Dùng `data-M3/workspace/khanh-20261119/corpus/` làm thư mục input. Manifest nằm tại `corpus/manifest.json`. Năm bảng `papers`, `references`, `bibtex`, `elements` và `hierarchy` nằm dưới `corpus/tables/`, mỗi bảng có 12 shard theo tài khoản.

## Ngoại lệ cần hai bên duyệt

- **M1** có 37 bài `MISSING_M1`. Lọc theo `m1_status` để xem ID và `m1_issue`. Riêng `READY_EMPTY` là bài đã kiểm và có 0 ứng viên arXiv.
- **M2** có 1.098 bài `EXCLUDED`. Lọc theo `m2_status` và `m2_exclusion_reason` để xem 717 `unresolved_citations`, 260 `partial_version`, 110 `gate_not_passed` và 11 `failed_version`.
- Có 5 bài gặp cả hai vấn đề. Tập sơ bộ gồm 18.870 bài có M1 đã xác minh và M2 `EXPORT_READY`. Giữ phạm vi 20.000 bài khi tính quota.

Khang kiểm corpus, chuẩn bị selection/split và template theo snapshot trên, rồi gửi lại Khánh. Hai bên duyệt ngoại lệ trước khi khóa selection. Khánh dùng bộ đã chốt để phân bài và chuẩn bị nhãn ở mốc tiếp theo. [Tài liệu bàn giao và số liệu theo tài khoản](../../../docs/milestone3/COMMON_INVENTORY_M3_HANDOFF.md)
