# Hợp nhất các sửa M1/M2 — 08/11/2026

## Phạm vi và cách giữ sửa của nhóm

Nhánh `fix/m2-parser-quality-pilot` được fast-forward từ `a39cb1b` tới commit mới nhất của nhóm `05ed4cc7b7c62db35c7634c9de6f9f36ff087e6c`, giữ đủ 7 commit upstream. Các thay đổi local được tích hợp theo từng khối; không chọn toàn bộ một phía khi gặp conflict. Có snapshot patch, untracked files và Git stash trước tích hợp để đối chiếu/khôi phục.

| Phần của nhóm được giữ | Kết hợp với phần local |
|---|---|
| `import/subimport`, ưu tiên thư mục của file import; `subfile/subfileinclude` chỉ đọc document body | Resolver tên có dấu chấm, fallback hoa/thường duy nhất và tên logic từ receipt M1 |
| Citation mapping theo từng version, fallback chữ hoa/thường có kiểm tra mơ hồ | Multicite có notes và citation macro đã khai báo |
| C3: cùng title/year và danh sách tác giả theo đúng thứ tự; initials phải trùng | Chuẩn typography initials, ID arXiv tường minh có chặn xung đột title/year/DOI |
| Chặn DOI bridge và giữ quyết định keep-separate; raw/key chỉ gộp khi có đủ bằng chứng | Bỏ các luật local gộp raw/fields quá rộng, giữ luật upstream nghiêm hơn; `et al./others` vẫn cần review |
| IEEE abstract là nội dung, metadata mới, appendix mini-TOC/header layout, compact lists, environment và restatable | Bổ sung acronym/unit, math alias/wrapper, heading template, scope macro đã chứng minh |

Các điểm tích hợp cần sửa riêng: hai bộ đọc cùng thêm title tcolorbox gây nhân đôi nội dung; lexer tiêu thụ header restatable khiến bộ nhận diện generated command của nhóm mất đối số; scanner có hai nhánh `let` trùng. Đã thống nhất xử lý và thêm regression tests. Bổ sung option màu nền title `colbacktitle` để giữ mẫu tcolorbox tĩnh mà upstream đã đọc được. Conditional rỗng, package trình bày IEEE và fallback renderer RevTeX được nhận bằng mẫu cụ thể; điều kiện chưa rõ có nội dung khoa học vẫn giữ lỗi.

## Phần local bổ sung

- Nhận diện biên math alias trước tách câu, kể cả spacing assignment trước eqnarray; chuẩn hóa công thức theo contract hiện tại, bảo toàn hàng/cột. Heading macro giữ literal prefix/suffix. Không tạo heading từ khai báo `let`; element định dạng rỗng không còn thành content rỗng.
- D3 xây lại parent theo ordered children, kiểm tra mất nội dung; nếu package expansion lỗi thì rollback đồng bộ cả version, vẫn giữ diagnostic lỗi.
- M1 có thể giữ source hợp lệ tên `aux.tex`/`con.tex`, hoặc hai tên khác chữ hoa/thường, bằng tên vật lý băm và receipt `source_paths` ánh xạ lại tên archive. M1 vẫn chỉ giữ `.tex/.bib`; không sửa byte TeX/BibTeX. Preparation, transport, gather và bibliography dùng cùng mapping; tiếp tục chặn traversal, symlink, file/directory conflict và mapping bị sửa. Dữ liệu raw cũ không tự được sửa bởi đổi code; những version M1 từng thất bại phải tải/chuẩn bị lại.
- Đọc thêm BibTeX comment, entry không có key với internal ID có provenance, grammar bibinfo/newblock và DOI/URL cân bằng. Không bịa missing citation key.
- Recovery `.bbl` là bundle offline riêng: kiểm archive đúng version, checksum tất cả manuscript bytes, root metadata có bằng chứng và bibliography khớp root. Hỗ trợ cả receipt tên vật lý được mã hóa. Parser không tự gọi API; downloader là lệnh người chạy chủ động gọi riêng, có giới hạn/rate-limit/resume.
- Notebook có `BIBLIOGRAPHY_RECOVERY_PATH = None` mặc định; checkpoint gắn code hash và digest recovery manifest, tránh dùng nhầm cache cũ.

## Kết quả xác nhận

| Bản chạy trên cùng 1.667 publication / 2.226 version | Qua gate M3 | Qua storage validation |
|---|---:|---:|
| Run ZIP cũ (số liệu manifest đã audit) | 218 | 1492 |
| Upstream `05ed4cc` trước khi áp dụng local | 453 | 1634 |
| Hợp nhất, raw preparation nguyên trạng | **567** | **1650** |
| Hợp nhất + recovery đã xác minh (23 version / 18 publication) | **575** | **1650** |

- Raw tăng ròng **114 bài** so với upstream: 118 bài mới qua gate, 4 bài trước pass nay cần xử lý/review. Tỷ lệ raw là 34,01%; có recovery là 34,49%. Trong 567 bài raw qua gate, 489 bài có version TeX và 78 bài chỉ `empty_no_tex`. Có recovery thì 497 bài có version TeX; không diễn giải 78 bài empty thành parse TeX thành công.
- Storage còn 17 publication không hợp lệ (đều có INVALID_STRUCTURE); không còn INVALID_SCHEMA element rỗng trong lượt replay này. Working output hợp lệ vẫn có thể partial và chưa đạt gate.
- Recovery giúp thêm 8 bài: 2606.15761, 2606.15988, 2606.16404, 2606.16642, 2606.16743, 2606.16766, 2606.16894, 2606.17353. Bundle dữ liệu là artifact riêng, không nằm trong commit.
- Full-corpus replay source SHA-256 (parsing/preparation/shared source paths): `785cac8b4557315120a0f0185285598e89f433e4fdcd264afa1048121116a6e9`, kiểm tra trước/sau giữ nguyên. Replay upstream dùng snapshot source riêng, không bị sửa bởi việc áp dụng local. Lượt hợp nhất cuối dùng 6 worker Python CPU local, không gọi API parse.
- **429/429 unit/integration tests pass**. Smoke giới hạn 35 publication ghi và đọc lại đủ 35 working output; 20 bài qua gate, xuất/đọc Parquet thật: papers 20, bibtex 841, elements 6691, hierarchy 6906, references 292. Batch backup local được ghi và xác minh; run partial do giới hạn 35 bài, không phải kết luận toàn corpus đã được ghi ra Parquet.

Các báo cáo còn lại cùng ngày là lịch sử từng revision, không đại diện cho bản hợp nhất này.

### Bốn bài trước pass nay cần xử lý

| Publication | Bằng chứng / lý do |
|---|---|
| 2606.15782 | Grammar bibliography mới đọc được title và authors thật, phát hiện reference Radford 2021 có `et al` ở hai version. Giữ quy tắc C3 nghiêm của nhóm, không tự gộp danh sách tác giả bị cắt. |
| 2606.15980 | Một version ghi tên đầy đủ, version khác ghi initials; parser mới trích được fields nên hiện pending identity. Không suy ra cùng tác giả chỉ từ initials/title/key. |
| 2606.16413 | Source dùng `\SI{48}-\SI{52}{\hertz}` và `\SI{24}`/`\SI{0.5}` thiếu unit argument. Giữ lỗi; chưa tự sửa hoặc đoán đơn vị. |
| 2606.16795 | Điều kiện ký tự TeX `\if\highres1 ... \else ... \fi` chưa được bộ đánh giá tĩnh hỗ trợ; trước đó parser giữ raw trong figure mà không chẩn đoán điều kiện. Cần bổ sung grammar có bằng chứng, không coi đây là lỗi crawler/preparation. |

### Lỗi còn lại theo publication

Các nhóm chồng lấp; không cộng để suy ra số bài loại. So sánh upstream → hợp nhất raw: unsupported 986 → 842; identity review 387 → 375; citation unresolved 215 → 212; bibliography missing 144 → 144; key conflict 82 → 77; root unresolved 42 → 36; include missing 22 → 11; storage invalid 33 → 17. Với recovery: bibliography missing còn 129 bài, citation unresolved còn 197 bài. Extraction thêm dữ liệu có thể làm lộ pending identity mới, vì vậy identity review khi bật recovery là 376 bài.

Dữ liệu preparation cũ vẫn có 10 publication chứa version source bị chặn/không hợp lệ từ M1; đổi parser hoặc cơ chế tên file không tự thay receipt thất bại cũ. Nhóm lỗi thiếu archive/HTTP, root mơ hồ, include ngoài whitelist và bibliography hỏng cần xử lý theo bằng chứng nguồn tương ứng.

Kiểm tra thêm M1 trên hai archive gốc đã tải từ lượt audit: `2606.16222v1` (`sec/con.tex`) và `2606.16656v1` (`aux.tex`) đều extraction `success`, lần lượt 17 và 20 file, toàn bộ byte retained khớp archive. Đây là kiểm tra ở thư mục riêng; không trộn bản sửa input vào số liệu replay raw cũ.

## Giới hạn

Chưa phải bộ thực thi đầy đủ TeX. Macro/package/scope động chưa được chứng minh, root mơ hồ, include ngoài whitelist, BibTeX hỏng thật, reference thiếu dữ liệu hay danh sách tác giả bị cắt vẫn có thể fail. Không tắt gate/validator để tăng số pass; không cam kết 1.667 bài đều qua.

Các số liệu full-corpus là parse → finalize → storage validation trên máy local với raw của hai ZIP, không phải benchmark Colab hoặc ghi/upload toàn bộ corpus lên Drive. Smoke test thực hiện ghi JSON, đọc lại, tạo batch backup local và xuất/đọc bảng Parquet thật. ZIP gốc và prepared raw không bị sửa, các run/artifact lớn ở `data/` được bỏ qua bởi Git.

## Chạy lại

Sau khi cập nhật nhánh và restart kernel, chạy lại M2 trên preparation gốc. Muốn dùng recovery thì chuyển cả bundle đã xác minh và cấu hình manifest trước khi chạy; xuất tables của một run cũ không áp dụng parser mới. Chi tiết: [hướng dẫn recovery](HUONG_DAN_RECOVERY_BIBLIOGRAPHY.md).

Kiểm tra source/test:

```sh
TMPDIR=/private/tmp python -m unittest discover -s tests -p 'test_*.py'
```

Thư viện test cần có pandas, nbformat, jinja2 và pyarrow cùng dependencies trong môi trường Python phù hợp. Kết quả kiểm chứng local được giữ ở `data/m2_integration_20261108/`; không đưa corpus, archive recovery hay virtualenv lên Git.
