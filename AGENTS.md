# Project conventions

- Use R for statistical work.
- Write small, focused functions with clear inputs and outputs. Keep code modular and readable; avoid elaborate functional abstractions and libraries added solely for functional programming.
- Put exploratory or one-off code written to answer individual questions in `scratch/`.
- Put code intended for the formal statistical analysis in `analysis/`.
- Default question-specific code to `scratch/` unless the user indicates it belongs in the formal analysis. Move or adapt it into `analysis/` when it becomes part of that work.
- Keep original data in `data/raw/` unchanged.
- Use paths relative to the project root, and run scripts from that root.
