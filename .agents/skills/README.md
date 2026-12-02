# Skill cho poster arXiv Reference Matching Pipeline

Codex và Antigravity tìm các skill đang dùng trong `.agents/skills/`. Bản HTML dùng để xem bố cục. Bản nộp theo [yêu cầu đồ án](../../docs/poster/README.md) là PowerPoint, một trang A2 dọc (420 × 594 mm).

| Skill | Dùng cho |
| --- | --- |
| [pptx-posters](pptx-posters/SKILL.md) | Dựng poster PowerPoint chỉnh sửa được, đúng khổ A2 và kiểm tra trước khi in. |
| [frontend-design](frontend-design/SKILL.md) | Thiết kế bố cục, kiểu chữ và phân cấp thị giác cho bản HTML. |
| [accessibility](accessibility/SKILL.md) | Rà độ tương phản, cấu trúc tiêu đề và bảng trên bản HTML. |
| [scientific-writing](scientific-writing/SKILL.md) | Biên tập nội dung học thuật, ghi nguồn, mẫu số và giới hạn kết quả. |
| [scientific-visualization](scientific-visualization/SKILL.md) | Thiết kế và xuất hình, biểu đồ khoa học rõ ràng. |
| [citation-management](citation-management/SKILL.md) | Đối chiếu tên bài, arXiv ID và BibTeX cho ví dụ dữ liệu thật. |

Trong Codex, gọi bằng `$pptx-posters` hoặc `$frontend-design`. Trong Antigravity, nhắc tên skill hoặc mở trực tiếp `SKILL.md` tương ứng.

[Taste Skill 2.5.1](design-taste-frontend/SKILL.md) cũng có sẵn trong repo cho các yêu cầu thiết kế website. Dùng `$design-taste-frontend` trong Codex hoặc gọi theo tên `design-taste-frontend` trong Antigravity. Nguồn: [Leonxlnx/taste-skill](https://github.com/Leonxlnx/taste-skill), [giấy phép MIT](design-taste-frontend/LICENSE).

[unslop-anything](unslop-anything/SKILL.md) dùng để rà UI/UX của website và ứng dụng. Trên bản HTML của poster, có thể dùng lệnh `review` để xem nhận xét về bố cục và dấu hiệu giao diện rập khuôn. Gọi bằng `$unslop-anything` trong Codex hoặc `/unslop-anything` trong Antigravity. [Nguồn tại commit eca9dacc](https://github.com/erkamyaman/unslop-anything/tree/eca9dacc25662d560cbd2a40691da9cd0a6d4cf4) · [giấy phép MIT](unslop-anything/LICENSE).

Danh mục nguồn của các skill đang dùng: [claude-code-templates](../skill-sources/claude-code-templates/catalog.md), [scientific-agent-skills](../skill-sources/scientific-agent-skills/catalog.md). Commit nguồn, mã băm và giấy phép nằm cạnh mỗi danh mục.

Các skill ngoài phạm vi poster được lưu cục bộ tại `.agents/skill-archive/skills/`. Git bỏ qua thư mục này và các app không quét nó theo đường dẫn skill của repo. Để khôi phục một skill, chuyển cả thư mục của nó trở lại `.agents/skills/`. Bản ghi nguồn đầy đủ nằm tại `.agents/skill-archive/skill-sources/`.

Kiểm tra frontmatter sau khi cập nhật skill bằng `ruby .agents/scripts/validate_skill_frontmatter.rb` từ gốc repo.
