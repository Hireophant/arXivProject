# Phân tích hợp nhất204 bài còn bị loại và các lỗi Schema19

## Kết luận dựa trên bằng chứng

204 bài không tương ứng với204 lỗi code M2. Rà lại đủ315 versions,1.516 file source khớp hash và10.276 key-version có hồ sơ cho thấy cần tách input thiếu, quyết định tài liệu/backend và lỗi parser đã tái hiện.

**Phát hiện mới trên bài thật:**2606-16662/v1,v2 bị block bởi include trong `IfFileExists` tùy chọn. Trước đây bài này nằm trong7 dependency review; nay có oracle và ablation để tách riêng. Đây là lỗi còn tồn tại, không kết luận nó mới phát sinh khi sửa19.

Ba mục của review19 vẫn giữ nguyên bằng chứng: Biber inheritance sai case, declaration trong literal làm mất reference, selector48MB quét thừa làm chậm gần gấp đôi. Hai mục correctness đó chưa được gán cho paper ID thật; selector là phép đo trên2606-15815, vốn không thuộc204 bài bị loại.

## Phân nhóm đủ204 bài sau khi kiểm tra sâu

| Nhóm chính | Bài | Versions của nhóm | Triệu chứng và hành động |
|---|---:|---:|---|
| Thiếu bibliography definition trong prepared version |159|235|202partial/33parsed;10.265 unresolved key-version. Khôi phục nguồn đúng version ở upstream, không bịa entry hay sửa parser bằng suy đoán.|
| Root review |22|35|24partial/11parsed, không unresolved. Giữ ambiguity khi nhiều compilation khác nhau; cần quyết định tài liệu có chứng cứ.|
| Dependency chưa có trong input, chưa chứng minh parser sai |6|11|11partial. Giữ missing include; không blanket-ignore.|
| Upstream blocked_input |10|23|12blocked/11parsed.12 lỗi gồm7HTTP404,3case-colliding archive paths,2unsafe archive path. Không tắt bảo vệ staging hoặc bỏ version.|
| Thiếu body2606-15889 |1|1|Failed; thiếu paper/main_final_body_arxiv.inc. Yêu cầu input, không tạo body giả.|
| Backend/case chưa xác định |5|8|11 unresolved key-version, cả8partial. Cần class/style/backend thật hoặc oracle phù hợp trước khi alias.|
| **M2 optional include —2606-16662** |**1**|**2**|**False blocker đã có bằng chứng; sửa cơ chế conditional/context.**|
| **Tổng** |**204**|**315**|Không đếm trùng giữa các nhóm chính.|

Hành động và liên kết bằng chứng **cho từng ID** đã xuất trong `data/m2_schema19_combined_review_20261115/combined_204_inventory.md` và`.json`. Hồ sơ key/file-dòng chi tiết vẫn nằm ở `data/m2_zip_schema18_20261115_review/evidence_204/<ID>.json`; kiểm tra source lại không phát hiện hash thay đổi.

## 1. Input bibliography:159 bài

Mỗi key còn unresolved đối chiếu được với hồ sơ version, source citation occurrences, output occurrences, selected bibliography declarations/files, definition candidates và kết quả tìm trong prepared version. Không có key mới thiếu hồ sơ so với kiểm kê trước. Không suy ra “M1 cào sai” chỉ từ kết quả không tìm thấy definition trong prepared: archive gốc/tác giả và bước preparation là các nguồn cần điều tra riêng khi xử lý input.

Ví dụ2606-15736 có citation ACCMOR:1981yww trong omegaSD.R1.tex:121 nhưng không có định nghĩa tương ứng trong prepared version;2606-15755 giữ các citation trong manuscript nhưng không xuất được bibliography do thiếu definitions. Đây không phải căn cứ để xóa citation, thêm metadata đoán hoặc lấy bibliography của version khác.

Giải pháp: xuất yêu cầu nguồn chính xác theo paper/version/key/library; khi input được khôi phục đúng phiên bản, chạy lại M2 và kiểm citation/metadata. Nếu tìm được definition hợp lệ ngay trong scope hiện tại mà M2 bỏ sót, lập repro và chuyển đúng key đó sang lỗi M2, không giữ nhãn input một cách mù quáng.

## 2. Root review:22 bài

Đã rà đủ22 IDs; các candidate và diagnostics hiện tại lưu trong `root_22_inventory.json` cùng hồ sơ từng bài. Có khác biệt nội dung thật; không được bỏ cảnh báo chỉ dựa vào tên file hoặc kích thước.

- 2606-16120/v1: main.tex là manuscript “Satellites and Telescopes…”, còn link_floer_setting.tex có title “A link Floer version of my ideas”; hai file standalone figure đã được loại auxiliary nhưng hai manuscript vẫn khác nhau.
- 2606-16349/v1: main.before_fcs_refs.tex, main.before_formalization.tex và main.tex là các bản draft khác nội dung. Tên main không chứng minh bản nào là phiên bản tác giả định xuất.
- 2606-17043/v1: có formatting example, main manuscript và method_draft.tex mang title khác; bỏ template cũng không tự giải quyết lựa chọn giữa hai manuscript.
- 2606-16313/v1: main.tex/arxiv.tex cùng title nhưng tree/content không đồng nhất theo probe đã lưu; không gộp chỉ vì title giống.
- 2606-16072/v1,v2: một IEEE template, một bản IEEE có nội dung phụ thuộc các Text/*_v3 và bản ACM khác. Một candidate ít node không chứng minh nó là helper: nó có các input/body riêng.
- 2606-16279/v1 có supplementary table riêng với deluxetable và dữ liệu Carrington rotations; không bỏ bảng chỉ vì không có abstract/title.
-Các bài main/supplement còn lại có nội dung phụ riêng; ví dụ2606-16475 supplement còn lớn hơn main. Chọn “file lớn nhất” không phải lời giải hợp lệ.

Giải pháp: quyết định compilation root có metadata/căn cứ tác giả rõ; xác định M2 contract có lấy supplement không. Chưa có policy/căn cứ thì giữ review. Chỉ gộp compilation trùng khi nội dung và bibliography scope tương đương; chỉ loại helper/template có bằng chứng nội dung. Không sửa source bằng cách xóa candidate, không hardcode ID/path, không tự gộp appendix vào main để đổi corpus semantics.

## 3. Sáu dependency còn lại

| Bài | Version | Source occurrence tiêu biểu | Dependency |
|---|---|---|---|
|2606-15791|v1–v3|main.tex:59|include colordefs|
|2606-15794|v1,v2|integrable.tex:12|input epsf|
|2606-16087|v1,v2|B-stronglybiconnectivity.tex:32|input amssym|
|2606-16437|v1,v2|Diagonalization.tex:13|input xy|
|2606-16842|v1|paper_template.tex:3|input epsf|
|2606-17163|v1|main.tex:9|input amssym.tex|

Các occurrence là source đang được gather; thiếu dependency trong prepared là thật. Một số dependency có trên TeX local không chứng minh runtime/input Colab có chúng hoặc parser được phép bỏ qua mọi macro mà chúng định nghĩa. Giữ review/input request nếu chưa có oracle chứng minh M2 đọc sai context. Không whitelist toàn bộ missing input hoặc mọi file `.inc/.tex` trong preamble.

## 4. Lỗi M2 bài thật2606-16662: conditional include tùy chọn

Source chính xác:

- v1:`zgq12345.tex:4`.
- v2:`zgqlll.tex:5`.

```tex
\IfFileExists{glyphtounicode.tex}{\input{glyphtounicode}\pdfgentounicode=1}{}
```

Current output: cả hai versions partial, missing_files chứa glyphtounicode,0unresolved; bài không ready. Parser đang theo input trong nhánh tùy chọn mà không xử lý điều kiện đúng context.

Hai lớp kiểm chứng độc lập:

1. Fixture trung tính dùng tên file đảm bảo không có, `IfFileExists` có false branch. pdflatex returncode0, log xác nhận FALLBACK_ACTIVE. Cùng input, M2 vẫn đi vào input của true branch và đánh partial. Đây chứng minh lỗi control-flow, không chỉ quy lỗi từ tên glyph.
2. Trên **bản sao temporary** của2606-16662, loại riêng hai dòng cấu hình glyph tùy chọn, không thay body/citation/library. Cả hai versions partial→parsed, export_ready false→true; **elements/hierarchy/bibtex giữ nguyên byte/SHA256**, lần lượt1465/2042/14rows. Prepared source gốc không đổi.

Evidence và lệnh chạy nằm trong `probe_optional_include.py` /`optional_include_evidence.json`. Ablation chỉ là phép kiểm chứng, không phải hướng sửa dữ liệu thật.

Giải pháp chung: xử lý include theo nhánh/context đúng, với filename literal và lookup có căn cứ; missing target của điều kiện có fallback không được coi như missing input bắt buộc trong nhánh đang chạy. Bảo vệ true branch/file có sẵn, false branch có nội dung, nested braces/comment/literal và macro chưa gọi. Không tự đánh false cho mọi check `.sty/.cls` chỉ vì package không có trong prepared. Trường hợp filename động/lookup chưa xác định phải giữ review rõ ràng, không đoán nhánh.

Chỉ fix này đã đủ tạo một trường hợp nghiệm thu cụ thể:2606-16662 phải hết false blocker, hai version parsed, giữ3JSONL của bài. Nếu không thay đổi nào khác, full corpus1464ready/203excluded,1877parsed/245partial; handoff Parquet tăng1465elements,2042hierarchy,14bibtex thành672755/837219/59418. Đây là hệ quả có điều kiện của bằng chứng, không phải con số để ép gate.

Đã quét315versions của204 bài:43 raw occurrences IfFileExists trong used files. Trong danh sách này,2606-16662 là trường hợp có missing_files tương ứng được chứng minh ở trên. Các check package, filename #2 trong macro và literature.bib phải giữ context, không được viết reducer áp dụng mọi occurrence một cách mù quáng.

## 5. Năm backend/case review

- 2606-16398:gehring_low-loss_2019→Gehring_Low-loss_2019, class optica-article.
- 2606-16734/v1–v3:1996A&AS..117..393B→1996a&as..117..393b;regalade→REGALADE;class Definitions/mdpi.
- 2606-17016/v1,v2:ContextBudget→contextbudget;article+acl.
- 2606-17050:Matlab_root→Matlab_Root;new-aiaa.
- 2606-17146:scoville2017→Scoville2017;aastex63.

Actual definitions và file/dòng đã ghi trong JSON. Backend/class/style tương ứng chưa được chứng minh đầy đủ từ input/runtime hiện có. Oracle BibTeX giải được key không tự chứng minh document thật dùng BibTeX. Chỉ mở alias sau chứng cứ backend thật và uniqueness toàn scope; Biber giữ exact. Không whitelist cả họ class từ tên.

## 6. Ba mục Schema19 còn lại và hướng sửa hẹp

Chi tiết đầy đủ: `docs/milestone2/REVIEW_SCHEMA19_20261115.md`.

- **S19-01:** Biber crossref parent sai case bị nhận metadata Parent. Biber oracle bỏ qua parent,18giữnull,19tựkếthừajournal/year. Tách alias citation khỏi record identity và chỉ áp policy case cho backend có chứng cứ; không inheritance casefold vô điều kiện.
- **S19-02:** declaration-looking text có brace mở trong verbatim nuốt bibitem keep phía sau;19còn đổi year của first từ2020→2021. LaTeX fixture compile thành công. Lọc literal/code context trước khi tính span declaration, giữ các sửa same-line/multiline wrapper đúng của19.
- **S19-03:**2606-15815 có anthology.bib48MB; đo5 cặp18vs19 cho median0.568102→1.100048s(+93.64%), cùng54bibrows và hash. Trace18một pass/library,19hai pass/library. Giữ exact-selection fast path khi không cần case alias; khi cần index toàn scope, tái dùng scan/index mà vẫn giữ collision/exact priority.

## Nghiệm thu không làm lỗi lại

Baseline correctness là source19 hiện tại **chưa commit**, phải snapshot đúng working tree trước khi sửa; HEAD bdf6664 chỉ là18. Giữ năm fixture gốc đã sửa. Baseline hiệu năng gồm18 để phục hồi selector và snapshot19 để nhận diện chi phí thay đổi mới. Không quay lui toàn source18 để đạt tốc độ.

Thêm test failing trước sửa cho4 mục đã có chứng cứ; sửa và chạy lại targeted/full suite, cache migration thật17/18/19 sang schema mới, fresh204/315+268/396+1667/2226 giữ manifest. Đối chiếu mọi artifact diff, metadata/citation/graph và Parquet multiset. Đo selector/full corpus trên đúng source cuối, nhiều cặp đổi thứ tự, lưu số thô/module path/hash/schema; mục tiêu không chậm hơn baseline phù hợp, không tự nhận chênh lệch là sai số.

Full suite độc lập trước sửa:790passed/4skipped/163subtests; không dùng con số888 chưa khớp log. Không được báo hoàn tất nếu còn regression, benchmark chưa đạt hoặc bước nghiệm thu chưa chạy. Không cam kết không có mọi lỗi chỉ từ một con số pass; phải xuất bằng chứng kiểm chứng được và ghi rõ phần chưa đủ dữ liệu.
