# Kiểm kê riêng 268 bài M2 bị loại — 15/11/2026

**Đã chạy fresh đủ 268/268 bài, 396/396 versions bằng đúng commit Schema17 ddb9bf1. Không có bài bị skip. 804 artifact và 268 stats.json khớp ZIP Colab. Không sửa parser, source đầu vào hoặc dữ liệu handoff.**

Kết luận quan trọng: không phải toàn bộ nhóm này do thiếu dữ liệu. Có **63 bài có vấn đề nội dung/nhận diện/gate của M2 đã chứng minh**, cùng một lỗi log riêng ở 2606-15889. Chưa dùng kết quả thử nghiệm chẩn đoán làm output M3.

Trong 63 bài này: **53 bài có lỗi khớp/trích xuất bibliography**, **11 bài bị gate chặn bởi root phụ trợ hoặc bản root trùng**, trùng nhau một bài (`2606-15845`). Đây không phải khẳng định cả 63 bài đều có nội dung body sai.

## 1. Phạm vi và độ phủ

- Fresh 268, skipped0, paper-task errors0; 0 export-ready như ZIP gốc.
- 396 versions: parsed64, partial319, blocked_input12, failed1. Một paper-task hoàn tất không có nghĩa mọi version parsed.
- Đủ 10.378 unresolved key-version, 56 diagnostics được pipeline ghi (42 multiple_root_candidates, 13 missing_include, 1 no_document_body), 12 blocked-input records.
- Truy vết thêm đủ 63 lần resolve input thất bại trên compilation path; 50 lần không có trong missing_files. Không coi tất cả graphic/package dependencies là lỗi crawl hoặc lỗi semantic của M2.
- 0 structural validation errors được ghi; mọi unresolved key có source context và output element evidence.
- Đối chiếu source M2 và 1950 source files: không bị thay đổi bởi audit. Giữ nguyên manifest preparation để không bỏ sót các versions chưa có thư mục.

## 2. Phân hoạch đủ 268 bài theo nhóm chính

Đây là phân hoạch không trùng để kiểm độ phủ. Chi tiết mỗi bài vẫn liệt kê mọi nhóm lỗi đồng thời.

| Nhóm chính | Bài |
|---|---:|
| Không có định nghĩa key trong prepared | 159 |
| Cần quyết định root/tài liệu chính | 22 |
| Có lỗi M2 đã chứng minh | 63 |
| Phụ thuộc TeX ngoài source | 7 |
| Nguồn bị chặn ở M1/preparation | 10 |
| Thiếu file thân bài đầu vào | 1 |
| Lệch key, cần xác minh backend | 6 |
| **Tổng** | **268** |

## 3. Toàn bộ unresolved keys đã được phân loại

| Kết quả kiểm chứng | Key-version | Bài |
|---|---:|---:|
| Không có định nghĩa tương ứng trong prepared | 10265 | 159 |
| M2: khớp key BibTeX sai hoa/thường | 88 | 52 |
| M2: bỏ alias mbibitem | 13 | 1 |
| Lệch case, backend chưa đủ bằng chứng | 12 | 6 |
| **Tổng key-version** | **10378** | **218 bài có unresolved** |

10265 key-version không có định nghĩa tương ứng trong bộ source/bibliography prepared sau khi đã tách case mismatch và macro mbibitem. Đây là bằng chứng thiếu/không khớp định nghĩa trong **đầu vào đang có**, không phải bằng chứng tự động rằng M1 đã crawl sai. Không tự điền entry hoặc mượn metadata references M1 thay cho BibTeX definition.

12 key-version thuộc 6 bài <code>2606-16300</code>, <code>2606-16398</code>, <code>2606-16734</code>, <code>2606-17016</code>, <code>2606-17050</code>, <code>2606-17146</code> có định nghĩa chỉ khác case; Oracle BibTeX trên thư viện thực tế đã resolve, nhưng backend trong source/class chưa được chứng minh đủ. Không gán lỗi M2 hoặc bật casefold vô điều kiện.

## 4. Các lỗi M2 có bằng chứng

| Mã | Vấn đề | Bài bị ảnh hưởng |
|---|---|---:|
| R268-01 | M2 khớp citation key không đúng luồng BibTeX | 52 |
| R268-02 | M2 không khai triển alias bibliography mbibitem | 1 |
| R268-03 | M2 đọc nhầm khai báo macro thành bibliography row #1 | 1 |
| R268-04 | M2 gate đếm hình standalone/template/documentation thành root cạnh tranh | 8 |
| R268-05 | M2 gate xem bản root trùng hệt là mơ hồ | 3 |
| R268-06 | M2 không ghi tên input .inc thiếu trong missing_files | 1 |

Các nhóm có trùng paper (đặc biệt R268-02/03); không cộng cột trên để suy ra số bài độc lập.

### R268-01 — Khớp key theo BibTeX

88 key-version thuộc 52 bài. Đã chạy **BibTeX trên chính các .bib được chọn, không sửa nội dung thư viện**, xác nhận engine tạo bibitem đúng spelling được cite. Source có bibliographystyle/backend=bibtex(8), hoặc class revtex4-2 được kiểm chứng tự ghi bibstyle trong một tài liệu tối thiểu tin cậy. M2 lọc/so sánh key case-sensitive nên bỏ entry hoặc vẫn báo unresolved. Ví dụ 2606-15910: gqa/GQA, pathvqa/PATHVQA; 2606-17008 dùng nocite{*}, entry đã tồn tại nhưng validator vẫn không nhận spelling được cite.

Oracle riêng cũng xác nhận **Biber có semantics khác**: LowerKey/lowerkey bị warning và không resolve. Vì vậy không được lowercase mọi key trên toàn pipeline. Hướng sửa: exact-match trước; alias duy nhất chỉ trong luồng có bằng chứng BibTeX, giữ spelling/ID nhất quán, phát hiện collision và kiểm tra cả nocite{*}.

### R268-02/03 — 2606-16164 có đủ references nhưng M2 đọc sai macro

Source SemiGpSewing-arXiv.tex:83 định nghĩa nc→newcommand; line108 định nghĩa mbibitem→bibitem. Có 15 mbibitem thật, 13 được cite. M2 không khai triển alias, bỏ 13 key; đồng thời đọc bibitem{#1} trong khai báo thành một row #1, authors chứa nhầm nhiều nội dung bài và title Springer, 1983.

Thử nghiệm có kiểm soát: chỉ khai triển lời gọi → 13 key được resolve, gate pass nhưng vẫn có **16 rows gồm #1 giả**. Chỉ loại khai báo → row #1 mất, nhưng 13 key vẫn unresolved. Làm đủ hai việc theo đúng nghĩa macro nguồn → **15 references thật, 0 unresolved**, gate pass. Do đó không được sửa riêng alias rồi nghiệm thu bằng mỗi chỉ số unresolved=0.

### R268-04 — Hình/template/documentation không phải root bài cạnh tranh

Đã xác minh trên các bài: <code>2606-15845</code>, <code>2606-15873</code>, <code>2606-16034</code>, <code>2606-16687</code>, <code>2606-16995</code>, <code>2606-17057</code>, <code>2606-17315</code>, <code>2606-17384</code>. Nhóm này gồm 4 bài có hình standalone và 4 bài kèm documentation/template (Elsevier docs, ACL template, BMVC author guidelines). Root bài đang chọn không đổi. Thử nghiệm chỉ bỏ cảnh báo cạnh tranh của đúng tài liệu phụ đã xác minh giữ nguyên cả ba artifact. 2606-15845 còn lỗi case key nên phải xử lý cả hai lỗi; thử nghiệm kết hợp xác nhận qua gate.

Không lọc chỉ bằng tên có chữ template: 2606-16842 đang dùng root paper_template.tex cho bản thảo. Những trường hợp còn nhiều bản bài chính/SI/draft khác nội dung tiếp tục review. 2606-16120 có hai hình standalone nhưng vẫn còn main.tex và link_floer_setting.tex khác nhau; **không tự hạ cảnh báo của bài này**.

### R268-05 — Root trùng hoàn toàn

Ba bài <code>2606-15753</code>, <code>2606-16048</code>, <code>2606-16918</code>: hai compilation paths có **expanded compilation text trùng SHA256**. M2 vẫn coi là hai root cạnh tranh. Chỉ gộp nhóm trùng cho mục đích gate, giữ root được chọn và provenance, làm cả ba bài qua gate mà **artifact không thay đổi**. Không gộp các root chỉ tương tự hoặc cùng title.

Đã kiểm tra thêm bibliography scope: các bản `.bib` tương ứng ở thư mục gốc và thư mục bản sao cũng trùng SHA256 trên cả ba bài. Hai bài dùng bibliography inline đã nằm trong compilation text được so sánh. Evidence: `duplicate_root_bibliography_scope.json`.

### R268-06 — Log thiếu input .inc, không phải M2 gây mất nội dung

2606-15889/v1: paper/main_final_arxiv.tex:46 input paper/main_final_body_arxiv.inc, file vắng trong prepared. Nội dung thiếu là vấn đề đầu vào. Lỗi M2 riêng: missing_files=[] vì suffix guard chỉ log .tex/.ltx hoặc tên không extension. Đổi riêng tên input sang .tex vẫn vắng → missing_include được ghi, nhưng version vẫn failed và artifact không đổi. Không được nói sửa log sẽ khôi phục bài.

## 5. Nhóm đầu vào và nhóm chưa được quyền tự kết luận

### Blocked input: 10 bài / 12 versions

| Paper/version | Bằng chứng download trong manifest M1 |
|---|---|
| <code>2606-15862/v2</code> | Source HTTP 404.; source directory không có |
| <code>2606-15862/v3</code> | Source HTTP 404.; source directory không có |
| <code>2606-16222/v1</code> | Unsafe archive path.; source directory không có |
| <code>2606-16511/v3</code> | Source HTTP 404.; source directory không có |
| <code>2606-16656/v1</code> | Unsafe archive path.; source directory không có |
| <code>2606-16665/v3</code> | Source HTTP 404.; source directory không có |
| <code>2606-16674/v3</code> | Source HTTP 404.; source directory không có |
| <code>2606-16767/v1</code> | Case-colliding archive paths.; source directory không có |
| <code>2606-17028/v2</code> | Source HTTP 404.; source directory không có |
| <code>2606-17110/v1</code> | Case-colliding archive paths.; source directory không có |
| <code>2606-17110/v2</code> | Case-colliding archive paths.; source directory không có |
| <code>2606-17283/v2</code> | Source HTTP 404.; source directory không có |

Tổng: HTTP404 bảy versions, Unsafe archive path hai versions, Case-colliding archive paths ba versions. Đây là trạng thái thất bại trước parser, không phải M2 làm mất source. Không tắt bảo vệ archive để né lỗi.

### Root còn cần review

Còn 26 bài / 30 versions có nhiều compilation entrypoints khác nhau sau khi tách các false positives đã chứng minh. Có main+supplement, nhiều bản manuscript, draft hoặc tài liệu khác. Đã ghi đầy đủ file/class/title/body counts và root đang chọn trong chi tiết từng bài. Không chứng minh root chọn sai chỉ từ việc có nhiều candidate; không xoá cảnh báo đồng loạt để tăng ready.

### Phụ thuộc input ngoài source

63 lần input không resolve được gồm: 13 lần gọi package TeX chuẩn (epsf/amssym/xy/glyphtounicode, gồm amssym.def), 3 colordefs, 13 .bbl, 33 nguồn hình .pdf_tex/.pgf/.tikz, 1 body .inc. Có 13 lần được log, 50 lần ngoài suffix bị bỏ khỏi missing_files, thuộc 16 bài.

kpsewhich xác nhận các package chuẩn tồn tại trong TeX Live cục bộ; điều đó không chứng minh chúng được cào thiếu, cũng không chứng minh Colab đã cài TeX. Không yêu cầu M2 đọc toàn bộ package hệ thống chỉ để hết warning. Phải phân biệt package/hình với nội dung và bibliography bắt buộc; việc nâng gate không khôi phục những file thực sự vắng.

## 6. Danh sách đầy đủ 268 bài

Mỗi link mở đúng dòng bắt đầu của paper trong bản chi tiết. Bản chi tiết chứa tất cả 396 versions, 10.378 keys và source context; JSON giữ thêm excerpt, element_id, hashes, oracle và toàn bộ diagnostics.

| STT | Paper | Versions | Unresolved | Nhóm chính | Lỗi M2 xác nhận |
|---:|---|---|---:|---|---|
| 1 | [2606-15736](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:7) | v1:partial; v2:partial | 78 | Không có định nghĩa key trong prepared | — |
| 2 | [2606-15740](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:119) | v1:partial; v2:parsed | 0 | Cần quyết định root/tài liệu chính | — |
| 3 | [2606-15753](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:159) | v1:parsed; v2:parsed; v3:parsed; v4:partial | 0 | Có lỗi M2 đã chứng minh | R268-05 |
| 4 | [2606-15755](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:227) | v1:partial | 39 | Không có định nghĩa key trong prepared | — |
| 5 | [2606-15761](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:286) | v1:partial; v2:partial; v3:partial | 40 | Không có định nghĩa key trong prepared | — |
| 6 | [2606-15769](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:374) | v1:partial | 2 | Có lỗi M2 đã chứng minh | R268-01 |
| 7 | [2606-15781](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:398) | v1:partial | 4 | Có lỗi M2 đã chứng minh | R268-01 |
| 8 | [2606-15787](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:424) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 9 | [2606-15791](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:447) | v1:partial; v2:partial; v3:partial | 0 | Phụ thuộc TeX ngoài source | — |
| 10 | [2606-15794](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:519) | v1:partial; v2:partial | 0 | Phụ thuộc TeX ngoài source | — |
| 11 | [2606-15799](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:565) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 12 | [2606-15809](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:588) | v1:partial | 1 | Không có định nghĩa key trong prepared | — |
| 13 | [2606-15810](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:609) | v1:parsed; v2:partial; v3:partial | 2 | Không có định nghĩa key trong prepared | — |
| 14 | [2606-15820](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:658) | v1:partial | 1 | Không có định nghĩa key trong prepared | — |
| 15 | [2606-15845](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:697) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01, R268-04 |
| 16 | [2606-15860](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:730) | v1:partial | 32 | Không có định nghĩa key trong prepared | — |
| 17 | [2606-15862](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:782) | v1:parsed; v2:blocked_input; v3:blocked_input | 0 | Nguồn bị chặn ở M1/preparation | — |
| 18 | [2606-15863](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:817) | v1:partial; v2:parsed | 1 | Không có định nghĩa key trong prepared | — |
| 19 | [2606-15867](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:851) | v1:parsed; v2:partial; v3:parsed | 0 | Cần quyết định root/tài liệu chính | — |
| 20 | [2606-15869](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:904) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 21 | [2606-15871](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:927) | v1:parsed; v2:partial | 13 | Không có định nghĩa key trong prepared | — |
| 22 | [2606-15873](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:973) | v1:partial; v2:partial | 0 | Có lỗi M2 đã chứng minh | R268-04 |
| 23 | [2606-15889](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:1043) | v1:failed | 0 | Thiếu file thân bài đầu vào | R268-06 |
| 24 | [2606-15910](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:1075) | v1:partial; v2:partial | 8 | Có lỗi M2 đã chứng minh | R268-01 |
| 25 | [2606-15917](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:1121) | v1:partial | 26 | Không có định nghĩa key trong prepared | — |
| 26 | [2606-15924](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:1167) | v1:partial | 1 | Không có định nghĩa key trong prepared | — |
| 27 | [2606-15931](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:1188) | v1:partial | 1 | Không có định nghĩa key trong prepared | — |
| 28 | [2606-15941](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:1209) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 29 | [2606-15945](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:1232) | v1:partial | 18 | Không có định nghĩa key trong prepared | — |
| 30 | [2606-15948](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:1270) | v1:partial; v2:partial | 326 | Không có định nghĩa key trong prepared | — |
| 31 | [2606-15960](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:1642) | v1:parsed; v2:partial | 17 | Không có định nghĩa key trong prepared | — |
| 32 | [2606-15961](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:1692) | v1:partial | 1 | Không có định nghĩa key trong prepared | — |
| 33 | [2606-15982](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:1713) | v1:partial | 0 | Cần quyết định root/tài liệu chính | — |
| 34 | [2606-15983](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:1740) | v1:partial | 42 | Không có định nghĩa key trong prepared | — |
| 35 | [2606-15985](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:1802) | v1:partial | 73 | Không có định nghĩa key trong prepared | — |
| 36 | [2606-15988](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:1895) | v1:partial | 52 | Không có định nghĩa key trong prepared | — |
| 37 | [2606-15993](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:1967) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 38 | [2606-15997](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:1990) | v1:partial | 20 | Không có định nghĩa key trong prepared | — |
| 39 | [2606-16005](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:2030) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 40 | [2606-16012](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:2053) | v1:partial | 75 | Không có định nghĩa key trong prepared | — |
| 41 | [2606-16014](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:2148) | v1:partial | 20 | Không có định nghĩa key trong prepared | — |
| 42 | [2606-16024](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:2188) | v1:partial; v2:partial | 48 | Không có định nghĩa key trong prepared | — |
| 43 | [2606-16030](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:2270) | v1:partial | 0 | Cần quyết định root/tài liệu chính | — |
| 44 | [2606-16034](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:2297) | v1:partial | 0 | Có lỗi M2 đã chứng minh | R268-04 |
| 45 | [2606-16038](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:2326) | v1:partial | 49 | Không có định nghĩa key trong prepared | — |
| 46 | [2606-16041](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:2395) | v1:partial; v2:partial | 1 | Không có định nghĩa key trong prepared | — |
| 47 | [2606-16048](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:2437) | v1:parsed; v2:parsed; v3:partial | 0 | Có lỗi M2 đã chứng minh | R268-05 |
| 48 | [2606-16049](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:2486) | v1:partial | 51 | Không có định nghĩa key trong prepared | — |
| 49 | [2606-16053](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:2557) | v1:partial | 60 | Không có định nghĩa key trong prepared | — |
| 50 | [2606-16072](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:2635) | v1:partial; v2:partial | 0 | Cần quyết định root/tài liệu chính | — |
| 51 | [2606-16080](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:2685) | v1:partial | 0 | Cần quyết định root/tài liệu chính | — |
| 52 | [2606-16084](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:2712) | v1:parsed; v2:parsed; v3:partial | 0 | Cần quyết định root/tài liệu chính | — |
| 53 | [2606-16087](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:2765) | v1:partial; v2:partial | 0 | Phụ thuộc TeX ngoài source | — |
| 54 | [2606-16100](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:2813) | v1:partial | 91 | Không có định nghĩa key trong prepared | — |
| 55 | [2606-16101](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:2924) | v1:partial | 58 | Không có định nghĩa key trong prepared | — |
| 56 | [2606-16120](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:3008) | v1:partial; v2:parsed | 0 | Cần quyết định root/tài liệu chính | — |
| 57 | [2606-16144](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:3072) | v1:partial | 24 | Không có định nghĩa key trong prepared | — |
| 58 | [2606-16149](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:3116) | v1:parsed; v2:parsed; v3:parsed; v4:partial; v5:partial | 3 | Không có định nghĩa key trong prepared | — |
| 59 | [2606-16156](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:3192) | v1:partial | 0 | Cần quyết định root/tài liệu chính | — |
| 60 | [2606-16164](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:3219) | v1:partial | 13 | Có lỗi M2 đã chứng minh | R268-02, R268-03 |
| 61 | [2606-16166](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:3254) | v1:partial; v2:parsed; v3:parsed | 3 | Không có định nghĩa key trong prepared | — |
| 62 | [2606-16182](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:3303) | v1:partial | 115 | Không có định nghĩa key trong prepared | — |
| 63 | [2606-16199](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:3438) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 64 | [2606-16207](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:3461) | v1:partial | 49 | Không có định nghĩa key trong prepared | — |
| 65 | [2606-16214](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:3536) | v1:partial; v2:partial; v3:partial | 153 | Không có định nghĩa key trong prepared | — |
| 66 | [2606-16218](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:3737) | v1:partial | 5 | Có lỗi M2 đã chứng minh | R268-01 |
| 67 | [2606-16222](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:3764) | v1:blocked_input | 0 | Nguồn bị chặn ở M1/preparation | — |
| 68 | [2606-16227](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:3778) | v1:partial | 1 | Không có định nghĩa key trong prepared | — |
| 69 | [2606-16233](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:3797) | v1:partial | 0 | Cần quyết định root/tài liệu chính | — |
| 70 | [2606-16252](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:3824) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 71 | [2606-16254](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:3847) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 72 | [2606-16259](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:3870) | v1:partial | 39 | Không có định nghĩa key trong prepared | — |
| 73 | [2606-16260](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:3929) | v1:partial | 37 | Không có định nghĩa key trong prepared | — |
| 74 | [2606-16270](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:3986) | v1:partial; v2:partial | 105 | Không có định nghĩa key trong prepared | — |
| 75 | [2606-16279](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:4125) | v1:partial | 0 | Cần quyết định root/tài liệu chính | — |
| 76 | [2606-16288](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:4152) | v1:parsed; v2:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 77 | [2606-16293](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:4188) | v1:partial | 53 | Không có định nghĩa key trong prepared | — |
| 78 | [2606-16300](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:4261) | v1:partial | 1 | Lệch key, cần xác minh backend | — |
| 79 | [2606-16312](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:4282) | v1:partial | 111 | Không có định nghĩa key trong prepared | — |
| 80 | [2606-16313](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:4413) | v1:partial | 0 | Cần quyết định root/tài liệu chính | — |
| 81 | [2606-16346](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:4441) | v1:parsed; v2:parsed; v3:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 82 | [2606-16349](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:4490) | v1:partial; v2:parsed; v3:parsed | 0 | Cần quyết định root/tài liệu chính | — |
| 83 | [2606-16354](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:4544) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 84 | [2606-16362](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:4567) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 85 | [2606-16363](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:4590) | v1:partial; v2:partial | 47 | Không có định nghĩa key trong prepared | — |
| 86 | [2606-16373](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:4671) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 87 | [2606-16388](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:4694) | v1:partial | 1 | Không có định nghĩa key trong prepared | — |
| 88 | [2606-16390](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:4715) | v1:partial | 66 | Không có định nghĩa key trong prepared | — |
| 89 | [2606-16395](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:4801) | v1:partial; v2:partial | 203 | Không có định nghĩa key trong prepared | — |
| 90 | [2606-16396](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:5038) | v1:partial | 89 | Không có định nghĩa key trong prepared | — |
| 91 | [2606-16398](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:5147) | v1:partial | 1 | Lệch key, cần xác minh backend | — |
| 92 | [2606-16404](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:5168) | v1:partial | 35 | Không có định nghĩa key trong prepared | — |
| 93 | [2606-16410](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:5223) | v1:partial; v2:partial | 0 | Cần quyết định root/tài liệu chính | — |
| 94 | [2606-16419](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:5271) | v1:partial | 24 | Không có định nghĩa key trong prepared | — |
| 95 | [2606-16420](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:5315) | v1:partial | 47 | Không có định nghĩa key trong prepared | — |
| 96 | [2606-16424](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:5382) | v1:parsed; v2:parsed; v3:partial | 11 | Không có định nghĩa key trong prepared | — |
| 97 | [2606-16426](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:5439) | v1:partial | 44 | Không có định nghĩa key trong prepared | — |
| 98 | [2606-16437](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:5503) | v1:partial; v2:partial | 0 | Phụ thuộc TeX ngoài source | — |
| 99 | [2606-16447](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:5553) | v1:parsed; v2:partial | 1 | Không có định nghĩa key trong prepared | — |
| 100 | [2606-16452](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:5587) | v1:partial | 51 | Không có định nghĩa key trong prepared | — |
| 101 | [2606-16457](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:5658) | v1:partial | 0 | Cần quyết định root/tài liệu chính | — |
| 102 | [2606-16459](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:5685) | v1:partial | 61 | Không có định nghĩa key trong prepared | — |
| 103 | [2606-16462](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:5766) | v1:parsed; v2:parsed; v3:partial | 2 | Không có định nghĩa key trong prepared | — |
| 104 | [2606-16465](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:5814) | v1:partial; v2:parsed | 1 | Không có định nghĩa key trong prepared | — |
| 105 | [2606-16475](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:5848) | v1:partial | 0 | Cần quyết định root/tài liệu chính | — |
| 106 | [2606-16481](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:5875) | v1:partial | 45 | Không có định nghĩa key trong prepared | — |
| 107 | [2606-16482](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:5940) | v1:partial | 22 | Không có định nghĩa key trong prepared | — |
| 108 | [2606-16494](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:5982) | v1:partial; v2:partial; v3:partial; v4:partial | 120 | Không có định nghĩa key trong prepared | — |
| 109 | [2606-16496](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:6164) | v1:partial; v2:parsed; v3:parsed | 1 | Không có định nghĩa key trong prepared | — |
| 110 | [2606-16497](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:6211) | v1:partial; v2:partial; v3:partial | 75 | Không có định nghĩa key trong prepared | — |
| 111 | [2606-16500](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:6334) | v1:parsed; v2:partial | 4 | Không có định nghĩa key trong prepared | — |
| 112 | [2606-16511](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:6371) | v1:parsed; v2:parsed; v3:blocked_input | 0 | Nguồn bị chặn ở M1/preparation | — |
| 113 | [2606-16519](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:6411) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 114 | [2606-16524](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:6434) | v1:partial | 26 | Không có định nghĩa key trong prepared | — |
| 115 | [2606-16550](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:6480) | v1:parsed; v2:partial | 0 | Cần quyết định root/tài liệu chính | — |
| 116 | [2606-16553](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:6520) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 117 | [2606-16564](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:6543) | v1:parsed; v2:partial | 4 | Không có định nghĩa key trong prepared | — |
| 118 | [2606-16583](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:6580) | v1:partial; v2:parsed | 13 | Không có định nghĩa key trong prepared | — |
| 119 | [2606-16587](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:6626) | v1:partial | 2 | Có lỗi M2 đã chứng minh | R268-01 |
| 120 | [2606-16588](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:6650) | v1:partial | 23 | Không có định nghĩa key trong prepared | — |
| 121 | [2606-16590](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:6693) | v1:partial; v2:partial | 60 | Không có định nghĩa key trong prepared | — |
| 122 | [2606-16596](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:6787) | v1:partial | 61 | Không có định nghĩa key trong prepared | — |
| 123 | [2606-16598](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:6868) | v1:partial; v2:partial | 2 | Có lỗi M2 đã chứng minh | R268-01 |
| 124 | [2606-16600](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:6908) | v1:partial; v2:parsed | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 125 | [2606-16614](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:6944) | v1:partial | 41 | Không có định nghĩa key trong prepared | — |
| 126 | [2606-16617](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:7005) | v1:partial | 12 | Không có định nghĩa key trong prepared | — |
| 127 | [2606-16642](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:7037) | v1:partial; v2:partial | 66 | Không có định nghĩa key trong prepared | — |
| 128 | [2606-16653](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:7137) | v1:partial; v2:partial | 2 | Không có định nghĩa key trong prepared | — |
| 129 | [2606-16656](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:7173) | v1:blocked_input | 0 | Nguồn bị chặn ở M1/preparation | — |
| 130 | [2606-16662](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:7187) | v1:partial; v2:partial | 0 | Phụ thuộc TeX ngoài source | — |
| 131 | [2606-16665](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:7233) | v1:parsed; v2:parsed; v3:blocked_input; v4:parsed | 0 | Nguồn bị chặn ở M1/preparation | — |
| 132 | [2606-16674](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:7286) | v1:parsed; v2:parsed; v3:blocked_input | 0 | Nguồn bị chặn ở M1/preparation | — |
| 133 | [2606-16675](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:7326) | v1:partial | 22 | Không có định nghĩa key trong prepared | — |
| 134 | [2606-16679](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:7368) | v1:partial | 23 | Không có định nghĩa key trong prepared | — |
| 135 | [2606-16687](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:7411) | v1:partial | 0 | Có lỗi M2 đã chứng minh | R268-04 |
| 136 | [2606-16698](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:7441) | v1:partial; v2:parsed | 1 | Không có định nghĩa key trong prepared | — |
| 137 | [2606-16699](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:7493) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 138 | [2606-16708](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:7516) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 139 | [2606-16711](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:7539) | v1:partial | 89 | Không có định nghĩa key trong prepared | — |
| 140 | [2606-16712](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:7648) | v1:partial | 50 | Không có định nghĩa key trong prepared | — |
| 141 | [2606-16714](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:7718) | v1:partial | 41 | Không có định nghĩa key trong prepared | — |
| 142 | [2606-16720](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:7779) | v1:partial | 2 | Có lỗi M2 đã chứng minh | R268-01 |
| 143 | [2606-16729](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:7803) | v1:partial | 2 | Có lỗi M2 đã chứng minh | R268-01 |
| 144 | [2606-16731](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:7827) | v1:partial; v2:partial | 8 | Có lỗi M2 đã chứng minh | R268-01 |
| 145 | [2606-16734](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:7873) | v1:partial; v2:partial; v3:partial | 6 | Lệch key, cần xác minh backend | — |
| 146 | [2606-16742](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:7927) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 147 | [2606-16743](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:7950) | v1:partial | 30 | Không có định nghĩa key trong prepared | — |
| 148 | [2606-16758](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:8000) | v1:parsed; v2:partial | 7 | Không có định nghĩa key trong prepared | — |
| 149 | [2606-16763](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:8040) | v1:partial | 27 | Không có định nghĩa key trong prepared | — |
| 150 | [2606-16766](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:8087) | v1:partial; v2:partial | 40 | Không có định nghĩa key trong prepared | — |
| 151 | [2606-16767](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:8161) | v1:blocked_input; v2:parsed | 0 | Nguồn bị chặn ở M1/preparation | — |
| 152 | [2606-16776](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:8188) | v1:partial; v2:parsed; v3:parsed | 2 | Không có định nghĩa key trong prepared | — |
| 153 | [2606-16778](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:8236) | v1:partial | 35 | Không có định nghĩa key trong prepared | — |
| 154 | [2606-16782](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:8291) | v1:partial; v2:partial | 2 | Có lỗi M2 đã chứng minh | R268-01 |
| 155 | [2606-16784](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:8331) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 156 | [2606-16785](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:8354) | v1:partial; v2:partial | 3 | Không có định nghĩa key trong prepared | — |
| 157 | [2606-16791](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:8391) | v1:partial; v2:partial | 64 | Không có định nghĩa key trong prepared | — |
| 158 | [2606-16820](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:8489) | v1:partial; v2:partial | 2 | Không có định nghĩa key trong prepared | — |
| 159 | [2606-16826](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:8521) | v1:partial | 37 | Không có định nghĩa key trong prepared | — |
| 160 | [2606-16833](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:8578) | v1:partial | 65 | Không có định nghĩa key trong prepared | — |
| 161 | [2606-16842](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:8663) | v1:partial | 0 | Phụ thuộc TeX ngoài source | — |
| 162 | [2606-16853](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:8689) | v1:partial | 3 | Có lỗi M2 đã chứng minh | R268-01 |
| 163 | [2606-16865](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:8714) | v1:partial | 27 | Không có định nghĩa key trong prepared | — |
| 164 | [2606-16874](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:8761) | v1:partial | 8 | Không có định nghĩa key trong prepared | — |
| 165 | [2606-16875](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:8789) | v1:parsed; v2:partial | 0 | Cần quyết định root/tài liệu chính | — |
| 166 | [2606-16877](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:8829) | v1:partial | 78 | Không có định nghĩa key trong prepared | — |
| 167 | [2606-16880](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:8933) | v1:partial | 66 | Không có định nghĩa key trong prepared | — |
| 168 | [2606-16882](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:9019) | v1:partial; v2:partial | 60 | Không có định nghĩa key trong prepared | — |
| 169 | [2606-16885](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:9113) | v1:partial; v2:partial | 95 | Không có định nghĩa key trong prepared | — |
| 170 | [2606-16888](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:9242) | v1:partial | 24 | Không có định nghĩa key trong prepared | — |
| 171 | [2606-16893](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:9286) | v1:partial; v2:partial | 114 | Không có định nghĩa key trong prepared | — |
| 172 | [2606-16894](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:9434) | v1:partial | 27 | Không có định nghĩa key trong prepared | — |
| 173 | [2606-16896](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:9481) | v1:partial | 56 | Không có định nghĩa key trong prepared | — |
| 174 | [2606-16899](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:9557) | v1:partial | 65 | Không có định nghĩa key trong prepared | — |
| 175 | [2606-16903](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:9642) | v1:partial | 103 | Không có định nghĩa key trong prepared | — |
| 176 | [2606-16912](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:9765) | v1:partial | 28 | Không có định nghĩa key trong prepared | — |
| 177 | [2606-16918](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:9813) | v1:partial | 0 | Có lỗi M2 đã chứng minh | R268-05 |
| 178 | [2606-16920](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:9840) | v1:partial | 38 | Không có định nghĩa key trong prepared | — |
| 179 | [2606-16934](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:9898) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 180 | [2606-16946](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:9921) | v1:parsed; v2:parsed; v3:parsed; v4:partial; v5:parsed | 1 | Không có định nghĩa key trong prepared | — |
| 181 | [2606-16948](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:9984) | v1:partial | 37 | Không có định nghĩa key trong prepared | — |
| 182 | [2606-16957](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:10041) | v1:partial | 33 | Không có định nghĩa key trong prepared | — |
| 183 | [2606-16961](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:10094) | v1:partial | 28 | Không có định nghĩa key trong prepared | — |
| 184 | [2606-16974](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:10142) | v1:partial; v2:partial; v3:partial | 1 | Không có định nghĩa key trong prepared | — |
| 185 | [2606-16975](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:10215) | v1:partial | 45 | Không có định nghĩa key trong prepared | — |
| 186 | [2606-16977](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:10280) | v1:partial; v2:partial | 78 | Không có định nghĩa key trong prepared | — |
| 187 | [2606-16981](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:10392) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 188 | [2606-16985](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:10415) | v1:partial | 36 | Không có định nghĩa key trong prepared | — |
| 189 | [2606-16992](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:10471) | v1:partial | 61 | Không có định nghĩa key trong prepared | — |
| 190 | [2606-16995](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:10552) | v1:partial | 0 | Có lỗi M2 đã chứng minh | R268-04 |
| 191 | [2606-16997](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:10581) | v1:partial | 24 | Không có định nghĩa key trong prepared | — |
| 192 | [2606-16998](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:10625) | v1:partial | 106 | Không có định nghĩa key trong prepared | — |
| 193 | [2606-17000](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:10761) | v1:partial | 21 | Không có định nghĩa key trong prepared | — |
| 194 | [2606-17002](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:10802) | v1:partial | 41 | Không có định nghĩa key trong prepared | — |
| 195 | [2606-17008](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:10863) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 196 | [2606-17015](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:10886) | v1:partial; v2:partial | 2 | Có lỗi M2 đã chứng minh | R268-01 |
| 197 | [2606-17016](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:10926) | v1:partial; v2:partial | 2 | Lệch key, cần xác minh backend | — |
| 198 | [2606-17019](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:10962) | v1:partial | 39 | Không có định nghĩa key trong prepared | — |
| 199 | [2606-17022](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:11021) | v1:partial | 535 | Không có định nghĩa key trong prepared | — |
| 200 | [2606-17026](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:11576) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 201 | [2606-17028](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:11599) | v1:parsed; v2:blocked_input | 0 | Nguồn bị chặn ở M1/preparation | — |
| 202 | [2606-17033](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:11626) | v1:partial | 60 | Không có định nghĩa key trong prepared | — |
| 203 | [2606-17043](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:11706) | v1:partial | 0 | Cần quyết định root/tài liệu chính | — |
| 204 | [2606-17044](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:11734) | v1:partial; v2:partial; v3:partial; v4:partial | 541 | Không có định nghĩa key trong prepared | — |
| 205 | [2606-17047](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:12337) | v1:partial | 103 | Không có định nghĩa key trong prepared | — |
| 206 | [2606-17049](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:12466) | v1:partial | 3 | Có lỗi M2 đã chứng minh | R268-01 |
| 207 | [2606-17050](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:12491) | v1:partial | 1 | Lệch key, cần xác minh backend | — |
| 208 | [2606-17057](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:12512) | v1:partial | 0 | Có lỗi M2 đã chứng minh | R268-04 |
| 209 | [2606-17061](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:12541) | v1:partial; v2:parsed | 0 | Cần quyết định root/tài liệu chính | — |
| 210 | [2606-17091](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:12579) | v1:parsed; v2:partial | 3 | Không có định nghĩa key trong prepared | — |
| 211 | [2606-17098](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:12615) | v1:parsed; v2:parsed; v3:parsed; v4:partial | 18 | Không có định nghĩa key trong prepared | — |
| 212 | [2606-17104](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:12692) | v1:partial | 9 | Không có định nghĩa key trong prepared | — |
| 213 | [2606-17110](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:12721) | v1:blocked_input; v2:blocked_input | 0 | Nguồn bị chặn ở M1/preparation | — |
| 214 | [2606-17112](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:12743) | v1:partial | 12 | Không có định nghĩa key trong prepared | — |
| 215 | [2606-17124](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:12775) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 216 | [2606-17129](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:12798) | v1:partial | 95 | Không có định nghĩa key trong prepared | — |
| 217 | [2606-17130](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:12913) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 218 | [2606-17133](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:12936) | v1:partial | 52 | Không có định nghĩa key trong prepared | — |
| 219 | [2606-17134](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:13008) | v1:partial | 66 | Không có định nghĩa key trong prepared | — |
| 220 | [2606-17136](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:13094) | v1:partial | 2 | Có lỗi M2 đã chứng minh | R268-01 |
| 221 | [2606-17137](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:13118) | v1:partial | 113 | Không có định nghĩa key trong prepared | — |
| 222 | [2606-17142](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:13251) | v1:partial | 103 | Không có định nghĩa key trong prepared | — |
| 223 | [2606-17146](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:13374) | v1:partial | 1 | Lệch key, cần xác minh backend | — |
| 224 | [2606-17150](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:13395) | v1:partial; v2:partial | 1224 | Không có định nghĩa key trong prepared | — |
| 225 | [2606-17154](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:14667) | v1:partial | 83 | Không có định nghĩa key trong prepared | — |
| 226 | [2606-17158](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:14770) | v1:partial; v2:partial | 144 | Không có định nghĩa key trong prepared | — |
| 227 | [2606-17159](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:14948) | v1:partial; v2:partial | 2 | Có lỗi M2 đã chứng minh | R268-01 |
| 228 | [2606-17163](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:14988) | v1:partial | 0 | Phụ thuộc TeX ngoài source | — |
| 229 | [2606-17165](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:15015) | v1:partial; v2:partial; v3:partial | 95 | Không có định nghĩa key trong prepared | — |
| 230 | [2606-17168](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:15158) | v1:partial; v2:partial; v3:parsed | 4 | Không có định nghĩa key trong prepared | — |
| 231 | [2606-17170](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:15209) | v1:partial | 2 | Có lỗi M2 đã chứng minh | R268-01 |
| 232 | [2606-17181](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:15233) | v1:partial | 23 | Không có định nghĩa key trong prepared | — |
| 233 | [2606-17183](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:15282) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 234 | [2606-17191](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:15305) | v1:partial | 75 | Không có định nghĩa key trong prepared | — |
| 235 | [2606-17198](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:15400) | v1:partial | 40 | Không có định nghĩa key trong prepared | — |
| 236 | [2606-17201](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:15460) | v1:partial | 13 | Không có định nghĩa key trong prepared | — |
| 237 | [2606-17205](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:15493) | v1:partial | 46 | Không có định nghĩa key trong prepared | — |
| 238 | [2606-17207](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:15559) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 239 | [2606-17220](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:15582) | v1:partial | 21 | Không có định nghĩa key trong prepared | — |
| 240 | [2606-17227](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:15623) | v1:partial | 38 | Không có định nghĩa key trong prepared | — |
| 241 | [2606-17234](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:15681) | v1:partial | 44 | Không có định nghĩa key trong prepared | — |
| 242 | [2606-17236](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:15745) | v1:partial | 60 | Không có định nghĩa key trong prepared | — |
| 243 | [2606-17246](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:15831) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 244 | [2606-17252](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:15854) | v1:partial | 0 | Cần quyết định root/tài liệu chính | — |
| 245 | [2606-17255](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:15881) | v1:partial | 67 | Không có định nghĩa key trong prepared | — |
| 246 | [2606-17261](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:15974) | v1:partial | 30 | Không có định nghĩa key trong prepared | — |
| 247 | [2606-17268](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:16024) | v1:partial | 47 | Không có định nghĩa key trong prepared | — |
| 248 | [2606-17270](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:16091) | v1:partial; v2:partial | 496 | Không có định nghĩa key trong prepared | — |
| 249 | [2606-17283](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:16621) | v1:parsed; v2:blocked_input | 0 | Nguồn bị chặn ở M1/preparation | — |
| 250 | [2606-17287](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:16648) | v1:partial | 50 | Không có định nghĩa key trong prepared | — |
| 251 | [2606-17293](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:16718) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 252 | [2606-17304](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:16741) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 253 | [2606-17314](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:16764) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 254 | [2606-17315](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:16787) | v1:partial | 0 | Có lỗi M2 đã chứng minh | R268-04 |
| 255 | [2606-17316](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:16816) | v1:partial | 50 | Không có định nghĩa key trong prepared | — |
| 256 | [2606-17320](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:16886) | v1:partial; v2:partial | 81 | Không có định nghĩa key trong prepared | — |
| 257 | [2606-17327](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:17001) | v1:partial | 0 | Cần quyết định root/tài liệu chính | — |
| 258 | [2606-17341](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:17028) | v1:partial | 77 | Không có định nghĩa key trong prepared | — |
| 259 | [2606-17343](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:17125) | v1:partial; v2:partial | 2 | Có lỗi M2 đã chứng minh | R268-01 |
| 260 | [2606-17353](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:17165) | v1:partial | 42 | Không có định nghĩa key trong prepared | — |
| 261 | [2606-17357](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:17227) | v1:partial | 86 | Không có định nghĩa key trong prepared | — |
| 262 | [2606-17360](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:17343) | v1:partial | 1 | Có lỗi M2 đã chứng minh | R268-01 |
| 263 | [2606-17361](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:17366) | v1:partial | 1 | Không có định nghĩa key trong prepared | — |
| 264 | [2606-17376](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:17385) | v1:partial | 32 | Không có định nghĩa key trong prepared | — |
| 265 | [2606-17384](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:17437) | v1:partial | 0 | Có lỗi M2 đã chứng minh | R268-04 |
| 266 | [2606-17386](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:17466) | v1:partial; v2:partial | 105 | Không có định nghĩa key trong prepared | — |
| 267 | [2606-17393](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:17605) | v1:partial | 19 | Không có định nghĩa key trong prepared | — |
| 268 | [2606-17398](/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md:17644) | v1:partial; v2:partial | 396 | Không có định nghĩa key trong prepared | — |

## 7. File bàn giao và giới hạn

Đối chiếu thêm ZIP Schema8 cho thấy cả 100 key lệch case đã unresolved từ bản đó; `2606-16164` đã có 13 key thiếu và row `#1` giả; các cảnh báo root phụ trợ/trùng và log thiếu `.inc` cũng đã tồn tại. **Đây là các vấn đề còn sót mới được phát hiện khi điều tra riêng nhóm bị loại, không phải bằng chứng bản Schema17 vừa làm hỏng những trường hợp này.** Evidence: `preexisting_schema8_evidence.json`.

- /Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/CHI_TIET_268_BAI.md — đủ từng bài, từng version, từng key.
- /Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/final_inventory.jsonl — kiểm kê đầy đủ có cấu trúc; final_summary.json là tổng hợp.
- /Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_268_inventory_20261115/rerun_268_schema17.tar.gz — output fresh riêng 268 bài, **working/audit only**, không dùng như handoff M3.
- case_matching_evidence.json + real_bibliography_case_oracles.json + documentclass_backend_oracles.json: chứng cứ case/backend.
- mbibitem_macro_proof.json, confirmed_ablation_results.jsonl, template_root_proof.json, combined_case_and_template_15845.json, missing_inc_diagnostic_proof.json: thử nghiệm chẩn đoán.
- actual_include_resolution_trace.json, unresolved_include_requests.json, external_tex_dependency_evidence.json: toàn bộ phụ thuộc input chưa resolve.

Hai lần kiểm tra toàn bộ thư viện (bỏ selector và mở mọi .bib hiện có) đều không giải quyết thêm exact-key unresolved nào. Các lỗi case cần alias/validation đúng semantics, không cần bỏ tối ưu selector và parse hết thư viện trong production. Không phát hiện source/input bị chỉnh sửa trong audit.

Kiểm kê này bao phủ mọi trạng thái, diagnostics và unresolved key của đúng tập 268 bài, cộng các vấn đề nguồn đã truy vết nêu trên. Không thể suy từ đó rằng đã chứng minh không còn mọi lỗi ngữ nghĩa chưa được parser báo. Không sửa code production, không đẩy output chẩn đoán vào M3, không commit/push.
