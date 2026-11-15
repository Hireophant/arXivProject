# Prompt hợp nhất: sửa lỗi M2 có bằng chứng, kiểm kê204 bài, giữ các sửa đúng và tối ưu hiệu năng

Hãy thực hiện sửa code trực tiếp trong `/Users/danhtruongnguyenthanh/Documents/arXivProject`, đúng nhánh `Danh-test-M2`. Không chỉ viết kế hoạch. Không commit/push. Giữ thay đổi có sẵn của người dùng; không sửa M1, prepared input, ZIP gốc hoặc xóa paper/version để thay đổi số liệu.

Mục tiêu: sửa bốn mục đã có bằng chứng dưới đây, kiểm kê hết204 bài còn bị loại, chỉ sửa thêm M2 khi chứng minh được lỗi; bảo toàn các sửa đúng trước đây và khôi phục/tối ưu đường xử lý selector/full corpus. Không ép mọi bài thiếu input thành ready. Không báo hoàn tất khi correctness hoặc benchmark còn chưa đạt.

## A. Đọc đúng evidence và chụp baseline trước khi sửa

Đọc đầy đủ:

1. `/Users/danhtruongnguyenthanh/Documents/arXivProject/docs/milestone2/PHAN_TICH_HOP_NHAT_204_VA_SCHEMA19_20261115.md`.
2. `/Users/danhtruongnguyenthanh/Documents/arXivProject/docs/milestone2/REVIEW_SCHEMA19_20261115.md`.
3. `/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_schema19_combined_review_20261115/combined_204_inventory.md` và`combined_204_inventory.json`.
4. `/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_zip_schema18_20261115_review/BANG_CHUNG_TUNG_BAI_204.md` và`evidence_204/<paper-ID>.json` trong cùng thư mục. Có đủ source file/dòng, key, definitions, input/download/gather evidence cho từng version.
5. `/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_schema19_independent_review_20261115/`: `probe_new_boundaries.py`, `probe_pipeline.py`, các JSON before/after18/19, `tex_biber_oracles.json`, `selector_independent.json`, `original_probes_schema19.json`, `fresh_reproduction.json`, `pytest_unsandboxed.log`, source hashes.
6. `/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_schema19_combined_review_20261115/`: `optional_include_evidence.json`, `probe_optional_include.py`, `conditional_include_scan.json`, `selector_expected_entries.json`, `root_22_inventory.json`, `combined_summary.json`.
7. Regression tests và evidence của các sửa M2 trước đây trong repo, bao gồm năm nhóm fixture gốc Schema18 đã được sửa trong19. Tài liệu lịch sử là evidence, không phải yêu cầu quay lại sửa những case đang đúng.

Xác nhận branch, HEAD, diff và interpreter. **Source19 đang nằm trong working tree chưa commit; HEAD bdf6664 là18.** Tạo snapshot baseline19 bất biến từ đúng trạng thái source/test hiện tại, ghi SHA256 và module path trước khi sửa. Không lấy `git show HEAD` rồi gắn nhãn19. Baseline18 thực dùng source bất biến từ bdf6664 hoặc bản export đã kiểm hash. Không reset/stash làm mất công việc người dùng.

Mỗi lỗi định sửa phải có: paper hoặc fixture ID, version, source file/dòng hay JSON pointer, actual output, expected output có căn cứ, nguyên nhân code, lệnh tái hiện. Viết test expected semantics phải FAIL trước sửa và PASS sau sửa. Không biến output sai hiện tại thành snapshot expected. Lỗi fixture không được gán cho bài thật nếu chưa có repro trên bài đó.

## B. Sửa bốn mục đã được chứng minh

### B1. S19-01: Biber inheritance sai case — regression19

Input `.bib`: `Parent` có journal=`Parent Journal`,year=2020; `child` có crossref=`parent`. Document explicit backend=biber, cite child.18 giữ child.journal/year null;19 tự kế thừa Parent Journal/2020. Biber oracle báo không tìm thấy crossref parent và bỏ qua. Đã tái hiện cả extract và process_paper.

Nguyên nhân: casefold fallback trong resolve_bib_inheritance áp vô điều kiện, không biết backend. Sửa hẹp: giữ record identity ổn định và alias citation tách riêng như19 đã làm; bỏ fallback vô điều kiện hoặc truyền policy backend có chứng cứ. Biber exact-case; nếu hỗ trợ casefold parent cho BibTeX thì phải đúng scope và uniqueness. Không quay lại đổi header parent trước inheritance.

Test bắt buộc: Biber wrong-case parent không nhận metadata, Biber exact parent vẫn kế thừa, BibTeX Parent/PARENT alias vẫn giữ child metadata, crossref/xdata, parent chain nhiều file, collision và explicit child fields. Không làm tái phát S18-01 đã sửa.

### B2. S19-02: Declaration trong literal nuốt bibitem thật — regression19

Fixture thebibliography có bibitem first/year2020, verbatim chứa literal `\newcommand{\unfinished}{`, rồi bibitem keep/year2021 sau end{verbatim}. LaTeX compile returncode0.18 xuất first+keep,ready=true;19 mất keep,first.year thành2021,unresolved=1,ready=false.

Nguyên nhân: tìm declaration trước khi loại match trong code/literal, span balanced kéo tới EOF. Sửa context trước khi parse declaration; đồng bộ vùng literal giữa declaration finder và consumer. Không thêm dependency/import vòng giữa gather và bib. Giữ khả năng xử lý declaration thật cùng dòng/nhiều dòng và wrapper đang được gọi.

Test bắt buộc: fixture trên qua iter_bibitems và process_paper, metadata first vẫn2020; text có brace chưa đóng trong verbatim/lstlisting/minted/code không được nuốt entry phía sau; các context literal hiện có; declaration thật, comments/escaped braces, optional args, newcommand/renewcommand/providecommand/DeclareRobustCommand/def. Không thay bằng mask hết dòng hay xóa đoạn sau literal.

### B3. S19-03: Selector48MB chậm gần gấp đôi — bài thật2606-15815

anthology.bib48.000.806bytes,54 cited keys; chọn14 entries từanthology và40 từcustom, tổng54 bibliography rows. Source19 nhận backendBibTeX=false nhưng vẫn lập toàn bộ exact/casefold index rồi select lần nữa. Đo5 cặp độc lập18→19/19→18: median0.568102→1.100048s(+93.64%), output hash giống nhau; trace hai pass/library thay vì một.

Khôi phục exact-selection fast path khi không có chính sách alias hoặc không cần index; chỉ xây phần index cần thiết và tái dùng scan khi cần. Giữ exact priority toàn scope, collision nhiều library, parent lookup và nocite semantics. Không quay lại resolve từng file riêng để lấy tốc độ. Không full-parse48MB thành mọi record hay cache lớn vô căn cứ. Profile chi phí trước/sau; tối ưu có đo và kiểm output.

Test correctness giữ đúng54 keys,14+40 entry nguồn, metadata/citation/hash; benchmark so baseline18 và snapshot19 thật trên cùng máy. Đây là mục hiệu năng, không được tuyên bố “đạt” chỉ vì tổng full corpus chỉ tăng0,4%.

### B4. Lỗi M2 bài thật2606-16662: include trong IfFileExists tùy chọn

v1 `zgq12345.tex:4`,v2 `zgqlll.tex:5`:

```tex
\IfFileExists{glyphtounicode.tex}{\input{glyphtounicode}\pdfgentounicode=1}{}
```

Hiện cả hai partial chỉ vì missing glyphtounicode,0unresolved. Oracle trung tính với file bảo đảm không tồn tại biên dịch thành công, chạy false branch; M2 lại theo input true branch và partial. Trên bản sao kiểm chứng bài thật, bỏ riêng cấu hình glyph tùy chọn làm cả2versions parsed/ready,3artifact JSONL byte-identical:1465elements,2042hierarchy,14bibtex. Đây là evidence; **không lấy việc xóa dòng source làm bản sửa**.

Sửa cơ chế conditional/include theo context/nhánh có căn cứ, không hardcode ID/glyphtounicode. Chỉ đánh missing input bắt buộc khi input thuộc nhánh phải đọc. Bảo vệ lookup và đường dẫn tương đối, balanced groups/comments/literal, uncalled declarations, file tồn tại→true branch, file không có→fallback đúng, fallback có nội dung, nested condition và same-line/include semantics. Không tự đánh false mọi check .sty/.cls chỉ vì package không có trong prepared; không tự đánh giá filename động như #2 khi chưa có context. Lookup chưa xác định phải có review rõ, không bịa nhánh hoặc blanket-ignore missing include.

Đã quét315versions của204 bài:43 raw occurrences IfFileExists, gồm package checks và #2 trong macro. Dùng danh sách đó để bảo vệ các context đã có. Không xây TeX interpreter rộng; xử lý phạm vi đã có chứng cứ và giữ review khi không xác định được. Thêm negative test cho include thiếu thật ngoài conditional: vẫn phải diagnostic/partial;2606-15889 thiếu body vẫn failed.

Nghiệm thu cụ thể B4:2606-16662/v1,v2 hết false blocker,parsed,3JSONL giữ byte. Nếu chỉ bài này đổi gate thì full1464ready/203excluded,1877parsed/245partial; Parquet672755elements/837219hierarchy/59418bibtex. Đây là hệ quả có điều kiện, không phải con số để sửa stats/gate cho khớp. Mọi thay đổi khác cần evidence riêng.

## C. Rà và xử lý đủ204 bài, không bỏ sót hoặc gán nhầm lỗi

Phân nhóm chính sau evidence mới:159input bibliography gap,22root review,6dependency review,10blocked upstream,1missing body,5backend review,1M2 conditional confirmed2606-16662. Tổng204bài/315versions;10.276 key-version có hồ sơ,1.516 source files khớp hash. Không nhân ba lỗi review19 thành lỗi cho mọi ID.

**159 bài/10.265 key-version thiếu definition:** kiểm source citation, library được chọn, file/dòng tìm definition và output. Nếu input thiếu thật, xuất yêu cầu khôi phục nguồn đúng version; không sửa parser, xóa citation, dựng metadata hay lấy library của version khác. Nếu tìm được definition hợp lệ trong scope mà M2 bỏ, bổ sung repro/test rồi mới chuyển thành lỗi M2 và sửa. Không kết luận tự động rằng M1 cào sai khi chưa đối chiếu archive gốc.

**22 root review:** đọc đủ candidate/content/include/bib scope trong root_22_inventory.json và hồ sơ từng bài. Có main+supplement/table, các draft và manuscript khác nhau; không chọn theo filename/kích thước/title giống. Ví dụ16120 có manuscript khác với main;16349 có3draft;17043 có main+method_draft+template;16279 có supplementary table thật. Helper/template chỉ được loại khi có chứng cứ nội dung. Hai compilation trùng chỉ gộp khi content và bibliography scope tương đương. Nếu cần quyết định main/supplement theo contract/tác giả mà chưa có căn cứ, giữ review và ghi quyết định còn thiếu; không tự thêm policy gộp/drop tài liệu hoặc hardcode IDs để làm ready. Việc review này không được ngăn thực hiện bốn sửa đã đủ evidence ở B.

**6 dependency review:**15791→colordefs(v1–v3);15794→epsf(v1,v2);16087→amssym(v1,v2);16437→xy(v1,v2);16842→epsf(v1);17163→amssym.tex(v1). Source file/dòng trong hồ sơ. Phân biệt include thực sự bắt buộc với context parser đọc sai. Không whitelist tên, bỏ hết preamble include hoặc cho qua body thiếu. Local TeX có package không chứng minh prepared/runtime Colab có nó. Chưa chứng minh M2 sai thì giữ dependency/input request.

**10 blocked upstream:** giữ12blocked versions và nguyên download/staging evidence:7HTTP404,3case-colliding archive paths,2unsafe archive path. Không bỏ version, không tắt kiểm unsafe/case collision để tăng ready; xuất yêu cầu xử lý upstream, không sửa M1 trong tác vụ này.

**2606-15889/v1:** thiếu paper/main_final_body_arxiv.inc; giữ failed và diagnostic. Không tạo body placeholder hoặc coi missing body như optional glyph include.

**5backend review/11key-version:**16398 gehring_low-loss_2019→Gehring_Low-loss_2019;16734/v1–v3 1996A&AS..117..393B→1996a&as..117..393b vàregalade→REGALADE;17016/v1,v2 ContextBudget→contextbudget;17050 Matlab_root→Matlab_Root;17146 scoville2017→Scoville2017. Có definition khác case nhưng chưa chứng minh backend của document. Chỉ alias khi class/style đang dùng hoặc oracle phù hợp chứng minh và target unique toàn scope. Oracle BibTeX đơn lẻ không chứng minh document thật dùng BibTeX. Biber giữ exact. Không whitelist tên class hoặc global casefold để nâng số.

Đầu ra kiểm kê phải có đủ204IDs và từng version: before/after, evidence source file/dòng/JSON pointer, key/root/backend, lỗi M2 đã chứng minh hay input/review, hành động, test liên quan và nguyên nhân chưa ready. Mọi unresolved key còn lại phải trỏ được evidence. Không gọi các bài không sửa là đã sửa xong.

## D. Bảo vệ dữ liệu, cache và sửa đúng trước đây

Giữ các sửa comment/percent/hash/verbatim, macros/wrappers/citation alias/control keys, crossref/xdata, root/include/dedup trước đây. Các5fixture gốc của18 đã đúng ở19 phải tiếp tục đúng. Không nới gate, xóa diagnostics hoặc giảm dữ liệu/versions để đạt tốc độ.

Nâng parser schema theo cơ chế repo khi thay semantics/output, kiểm source/schema thực tế trước đặt số mới. Migration dùng cache **thật**17,18,19→mới: rebuild lần đầu, skip khi không đổi, rebuild khi artifact hỏng/source/bib/include/conditional-target đổi. Đổi số schema trên cache mới không thay thế migration thật. Kiểm hash và artifact sau rebuild, không chỉ status. Không bắt phải sửa M1/input thật để chạy test: dùng fixture/temp copy.

Baseline19 corpus hiện tại:1667papers/2226versions,1463ready(1385cóelements+78empty_no_tex zero-output hợp lệ),1875parsed,247partial,12blocked_input,91empty_no_tex,1failed,10276unresolved. Working rows783920elements/983881hierarchy/62826bibtex. Không tự coi78empty_no_tex là lỗi hoặc bịa nội dung để tăng độ phủ.

## E. Bước nghiệm thu cuối bắt buộc, đúng source cuối cùng

Chạy targeted tests trước và full suite sau; log lệnh, returncode,pass/fail/skip/subtests và lý do từng skip. Mốc độc lập hiện tại790passed/4skipped/163subtests; không dùng888 chưa khớp log. Test thiếu fixture sẵn có phải khôi phục và chạy lại; không đổi expected hoặc skip test đang fail để pass. Test psutil cần quyền đọc tiến trình phải phân biệt lỗi môi trường với lỗi code.

Chạy fresh204/315,268/396 và full1667/2226 trên cùng prepared input,output mới,ép rebuild; trước chạy assert đúng ID/version inventory, giữ manifest cha và blocked versions. Không coi warm-cache run là fresh correctness test.

Đối chiếu mọi5001JSONL trước/sau: count/bytes/hash, field metadata theo record identity/alias, nội dung elements, citation→bib, dedup/rename, hierarchy roots/parents/cycles/dangling, versions/gate/markers. Mọi artifact/gate diff trên bài thật phải có nguyên nhân và test. Giữ các bài đã đúng; nếu phát hiện ready trước sai, chứng minh bằng evidence rồi sửa đúng, không cưỡng ép giữ ready sai để đạt số.

Parquet so multiset nội dung từng row với JSONL đúng gate, không lẫn excluded; giải thích thay đổi handoff16662. Bảo vệ63bài M2 đã phục hồi và16300, các case/schema regression cũ. Kiểm204không bỏ ID nào kể cả bài vẫn input gap/review.

## F. Hiệu năng phải đo đối chứng, không tuyên bố tối ưu bằng cảm tính

Đo trên baseline18 thật, snapshot19 thật và source mới cuối. Mỗi subprocess phải xác nhận cwd,module.__file__,source SHA256,schema; xem receipt tại output/benchmark/benchmark_receipt.json. Dùng cùng máy/runtime,Python/dependencies,workers,input,export/sampling; fresh outputs,không workload nặng khác. Không dùng PYTHONPATH thay cho đúng cwd; không đem hai máy Colab khác nhau làm chứng cứ nhân quả.

Selector48MB:ít nhất5cặp đổi thứ tự, giữ54keys,14anthology+40custom,metadata/hash đúng. Mục tiêu khôi phục thời gian và RAM hiệu quả so baseline18, không chấp nhận regression gần gấp đôi của19. Dùng profile/scan evidence để loại bottleneck, tránh full parse/index thừa và bộ nhớ/cache lớn không cần thiết.

Full corpus parse/export/total/RSS:ít nhất3cặp đổi thứ tự, so raw và median với18/19 cùng điều kiện; tối ưu vòng nóng có bằng chứng. Mục tiêu thời gian không tăng so baseline đối chứng và RAM không suy giảm. Nếu nhiễu chưa cho kết luận ổn định, tăng số cặp/báo chưa kết luận; không tự thêm allowance5–10%, không gọi+0,4% là “không tăng” khi chưa có căn cứ. Không lách bằng ít dữ liệu hơn, bỏversion,giảm export hoặc benchmark code khác source cuối. Nếu chưa đạt, profile,sửa,đo lại.

## G. Điều kiện dừng và bàn giao

Sau bất kỳ regression/failure nào: lưu evidence, thêm test bắt lỗi,sửa nguyên nhân và chạy lại các bước liên quan; trước kết luận nghiệm thu trên đúng source cuối. Không báo hoàn tất nếu bốn mục có evidence còn sai, test/corpus/cache/Parquet chưa đạt hoặc mục tiêu benchmark chưa đạt. Nếu vướng input/quyết định chưa có, ghi đúng phần chưa giải quyết thay vì đoán/sửa thêm code; hoàn thành mọi phần độc lập đã đủ căn cứ.

Bàn giao source diff có giải thích, tests trước-fail/sau-pass, source hashes, bảng đủ204bài/version/key có evidence, danh sách lỗi thực sự sửa và input/review còn lại, toàn bộ artifact/gate diff, cache results, full test log, benchmark raw/receipts/medians. Phân biệt lỗi bài thật, lỗi fixture và hiệu năng. Không hứa tuyệt đối không còn mọi lỗi chỉ từ số test pass; kết luận phải khớp chứng cứ đã chạy.
