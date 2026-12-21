// Init 将 counter 设为 0；循环体每次加 1；达到 4 时退出。
float initialized = set(0.0, "dsl_while_counter");
bool exit_condition = get_float("dsl_while_counter") >= 4.0;
float loop_body = set(get_float("dsl_while_counter") + 1.0, "dsl_while_counter");
float result = while(initialized, exit_condition, loop_body, 32);
return result;
