// Sequence 保证先创建变量，再检查变量是否存在。
float stored = set(0.75, "dsl_defined_demo");
bool exists = isdefined("dsl_defined_demo");
float result = exists ? 1.0 : 0.0;
return sequence(stored, result);
