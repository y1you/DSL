// Sequence 先执行写入分支，再执行并返回读取分支。
float stored = set(0.25, "dsl_sequence_demo");
float current = get_float("dsl_sequence_demo");
return sequence(stored, current);
