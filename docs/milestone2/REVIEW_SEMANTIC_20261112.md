# Review sau sửa semantic — 12/11/2026

Kết luận: lỗi cắt Plain TeX và rò References đã được sửa khi chạy fresh. Tuy nhiên còn **hai lỗi đã tái hiện**, trong đó có một regression mới ở paper 2606.16709 và một lỗi cache giữ output trước sửa. Không sửa parser trong lượt review này.

## Kiểm chứng

- Đọc diff hierarchy.py/bib.py và tests mới.
- **119 tests passed, 5 subtests passed**, gồm bộ semantic mới và suites audit/g8/runner/gather/bib/hierarchy/normalize/store/export log.
- Tự chạy fresh **toàn bộ 1.667 publication** vào `/tmp/m2-audit/review-semantic-20261112/full`, force=True, 8 workers, có export Parquet. Run ID `m2-20261112005714-f782c1e1`. Đây là lượt local kiểm regression, không phải benchmark Colab.
- Đối chiếu với output ZIP `Milestone2-20261111T161511Z-1-001.zip` đã giải nén tại `/tmp/m2-audit/latest/run/full`.
- Chỉ **13 publication đổi elements/hierarchy**, **1.654 publication còn lại giữ nguyên cả ba JSONL**. BibTeX JSONL của toàn bộ 1.667 publication không đổi.
- Chín paper sentinel 2606.17275, 2606.17014, 2606.17201, 2606.15739, 2606.16732, 2606.16619, 2606.16974, 2606.16084, 2606.15815 giữ cả ba JSONL byte-for-byte.
- Kiểm **5.001 artifact hash** đều khớp. Không duplicate element ID/dangling edge trong phép kiểm đã chạy.
- Handoff Parquet khớp toàn bộ JSONL của tập export-ready: 633.328 elements, 789.927 hierarchy edges, 54.732 BibTeX.

## Lỗi được sửa thành công trên nguồn thật

- **2606.15794:** 6 → **415 elements**, có lại prose thật bắt đầu `In this paper we study the integrability ...`. Không còn cắt tại \endgroup. Hai version vẫn partial vì các vấn đề chưa giải khác; không khẳng định đã hỗ trợ đầy đủ Harvmac.
- **2606.16683:** 20 → **0 sentence chứa \bibitem** từ References.
- **2606.17009:** 55 → **0**.
- **2606.17273:** 11 → **0**.
- Scan toàn output fresh không có sentence chứa \bibitem. Đây là kết quả scan kết hợp đọc nguồn bốn bài, không phải accuracy toàn corpus.

## [P1] Regression mới: \lstinline có options làm mất cấu trúc list ở 2606.16709

Vị trí: `src/m2/hierarchy.py::_VERB_RE` và `_next_unescaped_event`.

Source thật trong paper_content.tex:

```tex
where \lstinline[language=c]!struct fpX {intX_t value;}!.
... the following properties hold:
\begin{enumerate}
    \item The structure is not padded; i.e.,
    \lstinline[language=c]!sizeof(intX_t)==sizeof(struct fpX)!.
    \item A pointer to the structure is equivalent to a pointer to an integer
    of the same size.
\end{enumerate}
```

Regex hiện lấy ký tự ngay sau \lstinline làm delimiter. Nó chọn **`[`**, thay vì đọc `[language=c]` rồi chọn **`!`**.

Trace span bị bảo vệ sai bắt đầu tại lời gọi \lstinline trước list, kết thúc ở dấu `[` của lời gọi trong item đầu, nuốt cả `\begin{enumerate}`. Vì vậy:

| Kết quả | Baseline ZIP | Code sau sửa |
| --- | ---: | ---: |
| List node | 6 | 5 |
| Item node | 20 | 18 |
| Hai câu trong enumerate | Sentence nằm dưới item | Sentence thô bắt đầu bằng \item |

Paper vẫn parsed/export-ready, không diagnostic. Đây là regression đã thấy trên source thật, không chỉ thay số lượng node.

Probe tối thiểu cũng tái hiện:

```tex
\documentclass{article}\begin{document}
Intro \lstinline[language=c]!x!.
\begin{enumerate}
\item One \lstinline[language=c]!y!.
\item Two.
\end{enumerate}
\end{document}
```

Hiện tree chỉ có document và ba sentence, không có list/item.

Sửa cần thiết: parse đúng command inline code, đọc optional argument trước delimiter; chỉ bảo vệ span code thực tế. Dùng helper nhất quán ở scanner/Plain TeX nếu cùng gọi logic này. Thêm regression options/no-options và thử source thật 2606.16709; giữ bản sửa literal dollar đang hoạt động.

## [P1] Resume vẫn giữ output semantic lỗi trước sửa

Vị trí: `src/m2/run_m2.py::PARSER_SCHEMA_VERSION`, source/cache signature và nhánh resume.

Code semantic đã thay đổi nhưng parser schema vẫn **6**, giống ZIP baseline. Source fingerprint/marker/hash của output cũ vẫn hợp lệ về file nên không invalidate.

Tái hiện trên bản sao output baseline bài **2606.16683**:

- Gọi process_paper bằng code hiện tại, không --force.
- Trả **skipped**, export_ready=True.
- Output giữ **20 sentence chứa \bibitem** từ References.
- Trong khi fresh run của chính code này đã loại hết 20 sentence.

Sửa cần thiết: tăng parser semantic revision/schema cho lần thay đổi này hoặc gắn phiên bản parser vào cache signature thực sự. Cache output trước semantic fix phải rebuild khi resume. Thêm test dùng output/signature baseline 6 thay vì chỉ test sửa source.

Chạy output mới hoặc --force tránh được lỗi cache cho lượt hiện tại, nhưng không sửa hành vi resume mặc định.

## Bằng chứng máy đọc

`data/m2_comparison_20261111/latest/review_semantic_20261112.json` chứa summary full run, 13 paper thay đổi, trạng thái, checksums/parquet comparisons và sentinel checks.

Chưa tuyên bố mọi sentence/formula trong corpus đã được kiểm thủ công. Các findings trên giới hạn ở lỗi đã tái hiện; không yêu cầu refactor hoặc mở rộng ngoài nguyên nhân đó.
