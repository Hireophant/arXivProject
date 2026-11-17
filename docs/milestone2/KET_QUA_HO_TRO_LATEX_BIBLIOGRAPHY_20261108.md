# Kết quả bổ sung LaTeX và bibliography — 08/11/2026

> Báo cáo lịch sử của lượt kiểm tra trước khi hợp nhất upstream `05ed4cc`. Revision, số liệu và trạng thái commit/push bên dưới chỉ áp dụng tại thời điểm báo cáo. Kết quả tích hợp mới xem [KET_QUA_HOP_NHAT_20261108.md](KET_QUA_HOP_NHAT_20261108.md).

Đã sửa local trên nhánh `fix/m2-parser-quality-pilot`, base `a39cb1b2841925b1e7d689c63696b6c6fcb3f58c`. Chưa commit/push. Đây là kết quả mới, thay cho mốc 346 bài ở báo cáo lượt sửa trước.

## Kết quả trên đúng dữ liệu của hai ZIP

| Bản chạy | Bài đạt export-ready / 1667 | Tỷ lệ |
|---|---:|---:|
| ZIP M2 cũ, revision 1d01f92 | 218 | 13.08% |
| Nhánh nhóm đã sửa, base a39cb1b | 284 | 17.04% |
| Lượt sửa local trước | 346 | 20.76% |
| Bản hiện tại, chỉ raw preparation | 521 | 31.25% |
| Bản hiện tại + gói recovery đã xác minh | 528 | 31.67% |

- Tăng ròng **182 bài** so với lượt sửa trước; **310 bài** so với ZIP cũ.
- Có **1638 bài qua storage gate**, so với 1631 ở lượt sửa trước và 1494 ở pilot. Còn **29 bài** không qua storage gate. Working output hợp lệ vẫn có thể partial và chưa được M3 nhận.
- Trong 528 bài đạt có **450 bài chứa version TeX**, còn 78 bài chỉ có trạng thái `empty_no_tex`. Không lấy empty/no-TeX để diễn giải thành parse TeX thành công.
- Gói recovery gồm **23 version thuộc 18 bài**, có 23 `.bbl` gốc; giúp thêm **7 bài** qua gate so với cùng code không recovery: 2606.15761, 2606.15988, 2606.16404, 2606.16642, 2606.16743, 2606.16766, 2606.16894.
- Các phép đo đầy đủ gồm 1667 publication, 2226 version: parse → finalize → storage validation. Không ghi/upload toàn bộ corpus hoặc báo đây là benchmark Colab. Có 3 worker Python local; không dùng AI agent hay API để parse.

Source SHA-256 của lượt đo: `4dc0a7da665f59dd92a5f8608d4f83a2f4e26a87affb59df3d7728ebf18b0e50`. Script kiểm hash source trước/sau để không trộn code đang sửa vào một kết quả.

## Macro và LaTeX đã bổ sung

`latex_semantics.py`, `khang_macros.py`, `khang_lex.py`, `hierarchy.py`, `normalize.py`, `conditionals.py`:

1. **Acronym có định nghĩa trong source**: `ac/acs/acl/acf`, các dạng số nhiều và viết hoa, một số dạng `gls`, định nghĩa `acro/newacro/acrodef/newacronym/DeclareAcronym`. Có kế hoạch lần dùng đầu theo offset nguồn; dạng starred/stateless/reset/used và plural khai báo tường minh có kiểm thử. Không dùng một biến đếm mutable khiến parent/child render khác nhau. Key chưa khai báo hoặc nhiều định nghĩa mâu thuẫn vẫn lỗi.
2. **Unit/quantity**: `SI/si/SIrange`, `qty/unit/qtyrange`, các dạng number và `DeclareSIUnit`; giữ số, đơn vị và options, chỉ canonicalize tên tương đương. Custom unit chỉ được mở rộng khi có khai báo inline an toàn; structural command hoặc unit chưa biết vẫn lỗi. Nội dung công thức được bảo vệ, tránh đọc `physics` `\qty[...]`/`\qty(...)` thành `siunitx` quantity trong prose.
3. **Macro do bản thảo định nghĩa**: thêm macro body document-level duy nhất, trước mọi lần dùng, ở scope đã chứng minh; các math begin/end alias có cặp, wrapper display tự chứa; arity của định nghĩa source được ưu tiên trước signature package mới. Body có scope, redef, cycle hoặc command chưa chứng minh không được tự cho pass. Bổ sung nhận diện định dạng counter tĩnh kèm warning và source gốc.
4. **Lệnh văn bản/cấu trúc**: abstract dạng command, drop caps IEEE, ký tự Unicode, `texorpdfstring`, `textcolor` cả color model `[HTML]` và đối số một token đúng cú pháp TeX, acknowledgments/bmhead, một số metadata author/title, float và box tĩnh. Box title/body và list label được giữ; callback box động còn lỗi.
5. **Citation**: thêm họ citation một nhóm, multicite nhiều nhóm với global/local notes, source-defined citation wrapper đã chứng minh. Rewrite/check trên nội dung đã mở rộng, giữ nguyên note và thứ tự key.
6. **Điều kiện**: xử lý `iftrue/iffalse`, `newif` và flag file-local, `else/fi` lồng; bỏ include trong nhánh inactive trước khi resolve. Giữ độ dài/ký tự newline/offset. Phân biệt `\iff` với conditional; không nhận `\fi` trong comment thành control. Chỉ bỏ các nhánh PDF/graphics hoặc bibliography boilerplate đã chứng minh không ảnh hưởng prose. Flag phụ thuộc include/package/engine chưa rõ vẫn lỗi.
7. **Độ nhất quán output partial**: nếu mở rộng package thất bại, rollback theo cả version để parent và child dùng cùng chính sách chuẩn hóa. Giữ error gốc nên không biến partial thành pass, đồng thời tránh D3 giả do một parent còn raw và child đã cleanup. `textcolor` có body rỗng tường minh được loại khỏi prose trước khi tạo element, không tạo element rỗng.

Đây là grammar tĩnh có kiểm soát, chưa phải bộ thực thi đầy đủ TeX. Không thể gọi là hỗ trợ mọi macro/package khi `.sty/.cls` bị loại khỏi input, hoặc khi macro có cấu trúc/scope/catcode động chưa được mô hình hóa.

## Bibliography đã sửa và khôi phục

- Sửa đọc BibTeX comments, entry ẩn trong comment và entry không có key: giữ metadata thật, sinh ID nội bộ xác định từ raw, `original_key=None`, có warning; không tạo mapping cho citation key rỗng.
- Đọc thêm `bibinfo` của RevTeX và grammar `newblock`; tách tên theo semicolon hoặc surname-comma-initials; không lấy journal thay title đã có dấu ngoặc kép. Không bóc brace title bằng cách strip làm mất dấu đóng/mở.
- Đọc DOI/URL từ đối số cân bằng của `doi/url/href` và link tường minh. Giữ initials đúng như source, không tự mở rộng thành tên đầy đủ.
- Reference identity bổ sung bằng chứng raw/fields giống nhau, ID arXiv tường minh và fields giống nhau sau chuẩn typography; vẫn giữ DOI conflict, cluster bridge và quyết định keep-separate. Không gộp chỉ theo citation key hoặc title.
- `recovery.py` là gói bổ sung **offline**. `recovery_fetch.py` là bước tải riêng từ source arXiv đúng version. Mỗi archive phải chứa toàn bộ `.tex/.bib` trùng checksum preparation; `.bbl` khớp root được lưu ngoài raw cùng checksum/member path/URL/fingerprint. `.bib` hiện có được ưu tiên; recovered `.bbl` bù key thiếu.
- Gói 23 version đã kiểm thành công, không có manuscript mismatch. Ví dụ `2606.15761v1` có `main.bbl` thật trong source gốc nhưng không có trong raw M1 whitelist. Bài `2606.15761` nay qua gate với cả ba version và 17 reference sau unify.
- Lượt tải tiếp gặp HTTP 429 nên số source chưa lấy được còn pending. Downloader một kết nối, cách nhau ít nhất 3,2 giây, dừng khi 403/429, lưu partial/checksum và báo cáo để resume. Không tự vượt rate limit hoặc sinh bibliography thay dữ liệu thiếu.

M1 giữ `.tex/.bib` đúng yêu cầu đề. Lần sửa này không đổi whitelist M1, raw ZIP, receipt hay fingerprint preparation. Các source thiếu thật không thể được cứu chỉ bằng đổi validator. Parser M2 vẫn offline; mạng chỉ nằm ở lệnh recovery do người chạy gọi riêng.

## Lỗi còn lại và các ca trước pass nay cần review

Đếm **publication có mã lỗi**, các nhóm chồng lấp, không cộng thành số bài bị loại:

| Mã | Lượt trước (346) | Code mới, raw | Code mới + recovery |
|---|---:|---:|---:|
| UNSUPPORTED_CONTENT | 1182 | 951 | 951 |
| REFERENCE_IDENTITY_REVIEW | 300 | 288 | 289 |
| BIBLIOGRAPHY_MISSING | 144 | 144 | 129 |
| CITATION_UNRESOLVED | 249 | 246 | 230 |
| KEY_CONFLICT | 75 | 69 | 69 |
| ROOT_UNRESOLVED | 37 | 37 | 37 |
| INCLUDE_MISSING | 11 | 11 | 11 |
| INVALID_STRUCTURE | 24 | 17 | 17 |
| INVALID_SCHEMA | 12 | 12 | 12 |
| BIB_ENTRY_UNPARSED | 7 | 1 | 1 |
| PARSE_FATAL | 1 | 1 | 1 |
| SOURCE_MISSING_OR_INVALID | 10 | 10 | 10 |

Có **4 bài** thuộc nhóm 346 trước đây nay chưa đạt: 2606.15830, 2606.15980, 2606.16230, 2606.16487. Không giấu các ca này trong mức tăng ròng. Đọc bibliography đầy đủ hơn làm lộ các cặp `.bib/.bbl` hoặc các version dùng initials/tên đầy đủ, journal viết tắt, DOI/URL có ở một version nhưng thiếu ở version khác. Bằng chứng hiện tại chưa đủ theo chính sách identity để tự gộp. Chi tiết diagnostic từng bài ở `previously_ready_now_review.json`. Không tạo quyết định review giả hoặc tự mở rộng initials để lấy lại pass.

Số bài trước qua storage gate nay không qua: **0** (không).

Ưu tiên tiếp theo theo dữ liệu: macro/command và environment còn unsupported; tải tiếp source thiếu `.bbl` sau khi hết rate limit; xử lý candidate identity dựa bằng chứng nguồn; root/include/schema còn mơ hồ cần sửa theo từng source. 12 version blocked từ M1 và 91 no-TeX vẫn được giữ đủ trong coverage. Không hạ error thành warning hàng loạt hoặc bỏ version để tăng pass.

## Kiểm chứng và cách dùng

- **337 tests M2 đạt**, gồm source recovery, checksum/tamper, pipeline readback, macro/conditional/acronym/unit/citation, scope và negative cases chống chấp nhận nội dung chưa hiểu.
- `git diff --check` đạt. Patch được kiểm cả reverse trên working tree và apply sạch lên tracked source/test files của HEAD a39cb1b trong thư mục tạm.
- Chạy pipeline thật trên 35 bài đầu snapshot: ghi và đọc lại đủ **35 working publication**, **18 bài vào Parquet**. Đã đọc lại mọi bảng và đối chiếu row counts: `{'hierarchy': 6322, 'papers': 18, 'references': 245, 'elements': 6106, 'bibtex': 763}`. Backup dùng thư mục local, chưa xác nhận upload Drive/Colab thật.
- Gói recovery ZIP đã kiểm CRC và bytes manifest khớp gói đã đo.

Artifact:

- `data/m2_full_support_20261108.patch`: toàn bộ source/tests/notebook so với base, gồm 4 module mới và 3 file test mới.
- `data/m2_recovery_bundle_20261108.zip`: gói 23 version đã xác minh, gồm original archives và `.bbl`.
- `data/m2_full_support_20261108/comparison.csv`: so sánh đủ 1667 bài ZIP/pilot/lượt trước/code mới/code mới+recovery.
- `data/m2_full_support_20261108/summary.json`, `core.jsonl`, `recovered.jsonl`, `smoke.json`, `tests.log`: bằng chứng số liệu và kiểm chứng.
- `docs/milestone2/HUONG_DAN_RECOVERY_BIBLIOGRAPHY.md`: cách áp dụng patch, upload recovery bundle, đặt `BIBLIOGRAPHY_RECOVERY_PATH`, tải thêm source và giữ provenance.

Code sửa hiện chỉ ở local. Notebook clone remote chưa tự có code mới. Cần áp dụng patch/tích hợp source, khởi động lại import/kernel, rồi chạy **M2 mới**; chạy lại cell M3 trên output cũ không áp dụng được bản sửa này. Muốn dùng bibliography đã khôi phục thì upload cả bundle và đặt path manifest; để `None` chỉ nhận mức 521 bài của code mới với raw hiện có.

Tham chiếu grammar chính: [acronym](https://tug.ctan.org/macros/latex/contrib/acronym/acronym.pdf), [siunitx](https://tug.ctan.org/macros/latex/contrib/siunitx/siunitx.pdf), [physics](https://tug.ctan.org/macros/latex2e/contrib/physics/physics.pdf). Không tải/chạy TeX code trong source gốc.
