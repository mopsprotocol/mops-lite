{"id": "sort_keys_simple", "input_json": "{\"b\":1,\"a\":2}", "expected_canonical": "{\"a\":2,\"b\":1}", "expected_sha256": "d3626ac30a87e6f7a6428233b3c68299976865fa5508e4267c5415c76af7a772"}
{"id": "int64_min", "input_json": "{\"v\":-9223372036854775808}", "expected_canonical": "{\"v\":-9223372036854775808}", "expected_sha256": "9e52feb18cdc447ae70062ecd2e763c4d1cfac1607ac1b1499738f28cae639fb"}
{"id": "int64_max", "input_json": "{\"v\":9223372036854775807}", "expected_canonical": "{\"v\":9223372036854775807}", "expected_sha256": "4d5d642a64e3c1a8e596e38aee8553a52eac57e39cf8c545a0960260c9a9af7d"}
{"id": "int64_overflow_hi", "input_json": "{\"v\":9223372036854775808}", "expected_error": "signed 64-bit"}
{"id": "int64_overflow_lo", "input_json": "{\"v\":-9223372036854775809}", "expected_error": "signed 64-bit"}
{"id": "float_integral_collapse", "input_json": "{\"a\":1.0}", "expected_canonical": "{\"a\":1}", "expected_sha256": "015abd7f5cc57a2dd94b7590f04ad8084273905ee33ec5cebeae62276a97f862"}
{"id": "float_negative_zero", "input_json": "{\"a\":-0.0}", "expected_canonical": "{\"a\":0}", "expected_sha256": "45b619e97b5d9b029af4522e9ffb02fa99ff2bf226c82ee22a7cc10269a557e8"}
{"id": "float_dyadic_half", "input_json": "{\"a\":0.5}", "expected_canonical": "{\"a\":0.5}", "expected_sha256": "5e7f83714fa43d86a5e65479c3eaa9caedba322aa2bb637c7cf002fc9e895f23"}
{"id": "float_exp_dyadic", "input_json": "{\"a\":5e-1}", "expected_canonical": "{\"a\":0.5}", "expected_sha256": "5e7f83714fa43d86a5e65479c3eaa9caedba322aa2bb637c7cf002fc9e895f23"}
{"id": "float_lossy_point1", "input_json": "{\"a\":0.1}", "expected_error": "Non-lossless"}
{"id": "float_underflow", "input_json": "{\"a\":1e-400}", "expected_error": "Non-lossless"}
{"id": "float_overflow", "input_json": "{\"a\":1e400}", "expected_error": "Non-finite"}
{"id": "const_NaN", "input_json": "{\"a\":NaN}", "expected_error": "Non-finite"}
{"id": "const_Inf", "input_json": "{\"a\":Infinity}", "expected_error": "Non-finite"}
{"id": "const_NegInf", "input_json": "{\"a\":-Infinity}", "expected_error": "Non-finite"}
{"id": "duplicate_keys", "input_json": "{\"a\":1,\"b\":2,\"a\":3}", "expected_error": "Duplicate JSON member"}
{"id": "nfc_key_compose", "input_json": "{\"e\\u0301\":1}", "expected_canonical": "{\"é\":1}", "expected_sha256": "ddcfcf4765da163969972bb20660092ca2787782d9352d1d8a38e93f70acf3bf"}
{"id": "nfc_value_compose", "input_json": "{\"k\":\"e\\u0301\"}", "expected_canonical": "{\"k\":\"é\"}", "expected_sha256": "0ca09f1dffb485d259fc791100d48ad7ae9c17f52a2bb07b608c0e28fbca34a1"}
{"id": "nfc_key_collision", "input_json": "{\"\\u00c5\":1,\"\\u212b\":2}", "expected_error": "NFC Key Collision"}
{"id": "surrogate_in_key", "input_json": "{\"\\ud800\":\"x\"}", "expected_error": "Invalid Unicode scalar"}
{"id": "surrogate_in_value", "input_json": "{\"k\":\"x\\udfff\"}", "expected_error": "Invalid Unicode scalar"}
{"id": "nested_sort", "input_json": "{\"z\":{\"b\":2,\"a\":1},\"a\":[1, -3]}", "expected_canonical": "{\"a\":[1,-3],\"z\":{\"a\":1,\"b\":2}}", "expected_sha256": "7dd3107e3da68a7f20761613c35f19dca02367388e2d0f0f92544cee5070ed76"}
{"id": "string_escape_controls", "input_json": "{\"s\":\"line1\\nline2\\t\\\"q\\\"\"}", "expected_canonical": "{\"s\":\"line1\\nline2\\t\\\"q\\\"\"}", "expected_sha256": "51cfa8e44b277a6cfbfef321239037caa02846643491070c3e975e5835479078"}
{"id": "whitespace_ok", "input_json": "{ \"b\" : 1 , \"a\" : 2 }", "expected_canonical": "{\"a\":2,\"b\":1}", "expected_sha256": "d3626ac30a87e6f7a6428233b3c68299976865fa5508e4267c5415c76af7a772"}
{"id": "literals", "input_json": "{\"n\":null,\"t\":true,\"f\":false}", "expected_canonical": "{\"f\":false,\"n\":null,\"t\":true}", "expected_sha256": "22e00dc2f7b01420f940fbdbfbdf34fa0667cc6500186495023ba37722cbd05e"}
{"id": "empty", "input_json": "{\"o\":{},\"a\":[]}", "expected_canonical": "{\"a\":[],\"o\":{}}", "expected_sha256": "9bee7ebfc94b459dacb8cbc72cb2900e61f0aa42189df18329f84f92568f4f89"}
{"id": "unicode_preserved", "input_json": "{\"msg\":\"こんにちは\"}", "expected_canonical": "{\"msg\":\"こんにちは\"}", "expected_sha256": "10422ff7d5e20dea50561956a8916daaa0e6c7e447bae2bc086f2a399a2262f5"}
