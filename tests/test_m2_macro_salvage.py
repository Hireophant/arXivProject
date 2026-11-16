import unittest

from src.m2.gather import strip_comments
from src.m2.macros import expand_equation_macros


class MacroSalvageTests(unittest.TestCase):
    def test_comment_after_control_word_keeps_token_boundary(self):
        source = r"\ee% editor note" + "\nwhere the next sentence starts."
        self.assertEqual(strip_comments(source), r"\ee where the next sentence starts.")

    def test_nonumber_equation_alias_pair(self):
        source = (
            r"\newcommand{\beqn}{\begin{eqnarray}\nonumber}"
            r"\newcommand{\eeq}{\end{eqnarray}}"
            r"\begin{document}\beqn x=y \eeq\end{document}"
        )
        expanded, diagnostics = expand_equation_macros(source)
        self.assertEqual(diagnostics, [])
        self.assertIn(r"\begin{eqnarray} x=y \end{eqnarray}", expanded)

    def test_alias_closes_explicit_equation_only_when_open(self):
        source = (
            r"\newcommand{\ee}{\end{equation}}"
            r"\begin{document}\begin{equation}x=y\ee\end{document}"
        )
        expanded, diagnostics = expand_equation_macros(source)
        self.assertEqual(diagnostics, [])
        self.assertIn(r"\begin{equation}x=y\end{equation}", expanded)

        invalid = source.replace(r"x=y\ee", r"x=y\end{equation}\ee")
        _, diagnostics = expand_equation_macros(invalid)
        self.assertIn(r"unmatched_math_closer: \ee", diagnostics)

    def test_def_bibitem_wrapper_replaces_prior_cite_wrapper(self):
        source = (
            r"\newcommand{\re}[1]{\cite{#1}}"
            r"\begin{document}Body \re{real}."
            r"\def\re#1{\bibitem{#1}\label{#1}}"
            r"\begin{thebibliography}{9}\re{real} Real work.\end{thebibliography}"
            r"\end{document}"
        )
        expanded, diagnostics = expand_equation_macros(source)
        self.assertEqual(diagnostics, [])
        self.assertIn(r"Body \cite{real}.", expanded)
        self.assertIn(r"\bibitem{real}\label{real} Real work.", expanded)


if __name__ == "__main__":
    unittest.main()
