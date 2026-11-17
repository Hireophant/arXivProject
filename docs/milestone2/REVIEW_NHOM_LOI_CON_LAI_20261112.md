# Review sau sửa nhóm lỗi còn lại — 12/11/2026

**Kết luận: có tiến bộ rõ trên các lỗi đã nêu, nhưng chưa hoàn tất. Còn lỗi resume giữ output semantic cũ và References Harvmac vẫn lọt vào working hierarchy. Selector đúng hơn nhưng có hotspot chậm đã đo được. Không sửa source người dùng trong lượt review.**

## Kiểm tra thực sự đã chạy

- Đọc diff normalize/bib/macros/gather/hierarchy/runner, Harvmac module và tests mới.
- **130 tests passed, 13 subtests passed**; không skip các bài nguồn thật được dùng trong tests.
- Tái parse riêng 12 publication liên quan và probe resume output schema 7 trước sửa.
- Tự chạy fresh đủ **1.667 publication** trước/sau, cùng input/dependencies/8 workers/force=True/handoff export.
- Baseline source được lấy nguyên từ commit **b8f9093**, không trộn các bản sửa mới.
- Lặp thêm một cặp fresh trước/sau vì RSS của cặp đầu chênh hơn 10%.
- Đo selector riêng trên anthology.bib 48.000.806 byte, 54 key; mỗi bản ba lượt, raw input nằm sẵn trong memory.

Output sau sửa dùng để audit: `/tmp/m2-audit/review-final-groups-20261112/after-run/full`. Không gọi các lượt local này là benchmark Colab.

## Những phần đã sửa được

| Nhóm | Bằng chứng sau sửa |
| --- | --- |
| Cleanup escaped braces | 2606.16433 / 2606.17179 giữ wrapper đóng đúng; probe \left\{...\right\} không còn bị phá |
| Formula rỗng | 2606.16251 bỏ node $$$$; 2606.16462 bỏ equation rỗng; scan fresh toàn corpus không còn formula wrapper sai/empty canonical đã kiểm |
| Bib selector | Entry bị cắt ở 2606.16149, 2606.16428, 2606.16852 được khôi phục; tổng BibTeX 62.709 → 62.738, gồm Harvmac bổ sung |
| Equation macros | 2606.15814 formula 167 → 226; 2606.15827 160 → 256; 2606.16315 113 → 114; 2606.17149 42 → 43. Bốn paper chuyển parsed/export-ready |
| Harvmac một phần | 2606.15794 có 94 formula distinct, 6 section distinct liên version và 25 BibTeX unified; không còn formula definition chứa #1/#2 của thư viện |
| Git provenance | Helper từ cwd ngoài repo vẫn nhận đúng repository, không còn mặc định unknown/clean chỉ vì cwd khác |

Full run:

- 1.667 freshly processed, 0 skipped trong fresh run.
- Elements **785.149 → 785.522**.
- Unresolved **10.424 → 10.411**.
- Export-ready **1.384 → 1.390**; sáu paper mới qua gate là bốn paper macro, 2606.16428 và 2606.16852.
- 2606.16149 v1–v3 parsed, nhưng cả paper vẫn chưa ready vì citation khác ở các version sau.
- 159 paper đổi ít nhất một bảng. Ngoài paper mục tiêu, nhiều thay đổi là giữ lại dấu chấm/dấu đóng từng bị mất bởi cleanup; không xem count tăng/giảm là chứng minh accuracy.
- **5.001 hash/inventory** khớp, không phát hiện duplicate ID/key, dangling edge, multiple parent, cycle/disconnected node trong các checks đã chạy.
- Parquet khớp toàn bộ tập ready JSONL: **636.634 elements, 794.302 hierarchy edges, 54.969 BibTeX**.
- Scan sentence chứa \bibitem bằng 0; phép scan này không bắt được reference definitions dạng Harvmac, xem finding dưới.

## [P1] Semantic mới nhưng cache vẫn schema 7: resume giữ formula lỗi cũ

Vị trí: `src/m2/run_m2.py:32` và cache signature/resume.

PARSER_SCHEMA_VERSION vẫn bằng 7 như ZIP Colab baseline. Hash output cũ vẫn khớp vì file chưa bị thay đổi; input cũng không đổi. Do đó sửa normalize/macros/selector không tự kích hoạt rebuild.

Tái hiện trên bản sao output thật **2606.16433** từ ZIP Colab 12/11:

- Chạy process_paper bằng code mới, force=False.
- Trả **skipped**, export_ready=True.
- Vẫn giữ một formula kết thúc `\end{equation` thiếu dấu `}`.
- Code mới chạy fresh đã sửa được chính formula đó.

Cần tăng semantic/cache revision cho lần thay đổi này và kiểm migration schema 7 → revision mới; cache mới không đổi vẫn phải skipped. Test schema cũ hiện chỉ bao phủ các lần nâng trước, chưa bao phủ chính lần sửa này. Không chỉ dùng --force làm giải pháp cho resume mặc định.

## [P1] Harvmac reference definitions vẫn là sentence trong body

Vị trí: `src/m2/harvmac.py::adapt_harvmac_text` / ranh giới bibliography.

Adapter trích được bibliography nhưng vẫn giữ các block `\lref\Key{...}` trong text chuyển cho hierarchy. `\listrefs` chưa được xử lý thành ranh giới/rendering references phù hợp.

Nguồn thật **2606.15794**, output fresh mới có **26 sentence chứa \lref**. Ví dụ:

```tex
\lref\Giveon{ A. Giveon, N. Itzhaki and D. Kutasov,
``$T{\bar T} $ and LST,'' JHEP 07, 122 (2017)
doi:10.1007/JHEP07(2017)122 [arXiv:1701.05576 [hep-th]]. }
```

Đây là bibliography definition, không phải prose thân bài. Trước sửa có 27 sentence chứa \lref (còn cả library definition); sau sửa giảm còn 26 nhưng chưa đạt exclusion. Paper vẫn partial nên chưa lọt handoff; không gọi đây là lỗi mới trên tập M3 mà là phần Harvmac chưa hoàn tất.

Cần tách extraction reference definitions khỏi body parsing; giữ entries/citation mapping nhưng không đưa definitions vào sentence. Dùng balanced token parsing và bảo vệ comments/code/declarations, không xóa mọi đoạn có chữ \lref hoặc cắt hết phần sau một điểm. Test full process trên source thật, kiểm không còn reference definitions trong AST, không chỉ assert 5 section/86 equation từ raw source snippet.

## [P2] Selector đúng hơn nhưng parse cả entry không được chọn

Vị trí: `src/m2/bib.py::select_entries`.

Bản mới gọi `_parse_entry` cho từng entry trước khi kiểm key, nên vẫn parse các fields của toàn thư viện dù chỉ cần 54 key. Đây là phần chưa giữ được tối ưu lọc sớm.

Đo anthology.bib 48 MB của **2606.15815**, ba lượt mỗi bản:

- Baseline median **0,058123 s**.
- Sau sửa median **1,014371 s**.
- Selector riêng chậm khoảng **17,45 lần**; các số đo lặp ổn định.

Không quay lại regex sai ranh giới @. Hướng tối ưu: scan top-level spans đúng lexical state, skip nhanh entry không được chọn mà không materialize/parse mọi field; chỉ parse selected entries cùng string/preamble cần thiết. Giữ benchmark real file và các entry có @ trong field.

## Hiệu năng toàn corpus: không kết luận từ hotspot hoặc một lượt RSS

Cùng máy, environment, input, 8 workers, fresh và handoff export, hai lượt mỗi bản:

| Chỉ số | Baseline b8f9093 | Sau sửa |
| --- | --- | --- |
| Parse | 11,248 / 11,280 s | 11,531 / 11,823 s |
| Parse + export | 16,042 / 15,902 s | 16,163 / 16,646 s |
| Peak parse RSS | 1.094 / 1.184 MiB | 1.207 / 1.143 MiB |

Trung bình parse+export tăng khoảng **2,7%**, parse tăng khoảng **3,7%**. RAM ranges chồng lấn; không kết luận tăng RAM 10% chỉ từ cặp đầu. Toàn pipeline chưa bị chậm mạnh, nhưng hotspot selector 48 MB là chậm có bằng chứng và còn tối ưu được theo thiết kế lọc sớm.

Các trạng thái thiếu dependency/root ambiguous/blocked source vẫn còn; không đổi chúng thành parsed chỉ để tăng gate. Không khẳng định mọi semantic của 159 paper thay đổi đã được annotation thủ công.

## Bằng chứng lưu

- `data/m2_comparison_20261111/remaining_20261112/review_after_fixes_20261112.json`: full run diff, hash/tree/Parquet và performance cặp đầu.
- `data/m2_comparison_20261111/remaining_20261112/review_after_fixes_probes_20261112.json`: tests, lỗi resume, Harvmac leak và selector benchmark, hai cặp fresh performance.

Không commit/push hoặc thay đổi code trong lượt review này.
