pub const TYPE_NAMES: [&str; 13] = [
    "bool", "int", "int2", "int3", "int4", "float", "float2", "float3", "float4", "float2x2",
    "float3x3", "float4x4", "string",
];
pub const KEYWORDS: [&str; 1] = ["return"];
pub const BUILTINS: [&str; 52] = [
    "get_bool",
    "get_int",
    "get_int2",
    "get_int3",
    "get_int4",
    "get_float",
    "get_float2",
    "get_float3",
    "get_float4",
    "get_string",
    "sample_gray",
    "sample_color",
    "decode_snorm",
    "dot",
    "abs",
    "min",
    "max",
    "clamp",
    "saturate",
    "lerp",
    "pow",
    "pow2",
    "sqrt",
    "rsqrt",
    "floor",
    "ceil",
    "frac",
    "sign",
    "step",
    "smoothstep",
    "length",
    "distance",
    "normalize",
    "cross",
    "reflect",
    "radians",
    "degrees",
    "rcp",
    "mad",
    "sin",
    "cos",
    "tan",
    "exp",
    "log",
    "log2",
    "atan2",
    "cartesian",
    "rand",
    "set",
    "isdefined",
    "sequence",
    "while",
];
pub const CONVERSION_BUILTINS: [&str; 4] = ["to_float", "to_float2", "to_float3", "to_float4"];
pub const DESIGNER_VARIABLES: [&str; 9] = [
    "$time",
    "$pos",
    "$sizelog2",
    "$size",
    "$physicalsize",
    "$normalformat",
    "$tiling",
    "$pixelratio",
    "$uvtile",
];

const BINARY_OPERATORS: [&str; 15] = [
    "=", "+", "-", "*", "/", "%", "<", "<=", ">", ">=", "==", "!=", "&&", "||", "?",
];

pub fn format_source(source: &str) -> String {
    let mut formatted_lines = Vec::new();
    for raw_line in source.lines() {
        let tokens = format_tokens(raw_line);
        if tokens.is_empty() {
            if formatted_lines
                .last()
                .is_some_and(|line: &String| !line.is_empty())
            {
                formatted_lines.push(String::new());
            }
            continue;
        }
        let indentation = if raw_line.starts_with(' ') || raw_line.starts_with('\t') {
            "    "
        } else {
            ""
        };
        let mut line = String::new();
        let mut previous = String::new();
        for token in tokens {
            if token.starts_with("//") {
                if !line.is_empty() && !line.ends_with(' ') {
                    line.push(' ');
                }
                line.push_str(&token);
                break;
            }
            if token == ";" {
                line = line.trim_end().to_owned();
                line.push(';');
                formatted_lines.push(format!("{indentation}{line}"));
                line.clear();
                previous.clear();
                continue;
            }
            if token == "," {
                line = line.trim_end().to_owned();
                line.push_str(", ");
                previous = token;
                continue;
            }
            let is_unary = (token == "-" || token == "!")
                && (previous.is_empty()
                    || BINARY_OPERATORS.contains(&previous.as_str())
                    || matches!(previous.as_str(), "(" | "[" | ","));
            let needs_space = !line.is_empty()
                && !line.ends_with(' ')
                && !matches!(
                    token.as_str(),
                    "," | ";" | "(" | ")" | "[" | "]" | "}" | "."
                )
                && !matches!(previous.as_str(), "(" | "[" | "{" | ".");
            if BINARY_OPERATORS.contains(&token.as_str()) && !is_unary {
                line = line.trim_end().to_owned();
                line.push_str(&format!(" {token} "));
            } else {
                if needs_space {
                    line.push(' ');
                }
                line.push_str(&token);
            }
            previous = token;
        }
        if !line.trim_end().is_empty() {
            formatted_lines.push(format!("{indentation}{}", line.trim_end()));
        }
    }
    while formatted_lines.last().is_some_and(|line| line.is_empty()) {
        formatted_lines.pop();
    }
    if formatted_lines.is_empty() {
        String::new()
    } else {
        format!("{}\n", formatted_lines.join("\n"))
    }
}

pub fn declared_symbols(source: &str) -> Vec<(String, String, usize)> {
    let mut symbols = Vec::new();
    let mut line = 1;
    let mut index = 0;
    let characters: Vec<char> = source.chars().collect();
    while index < characters.len() {
        if characters[index] == '\n' {
            line += 1;
            index += 1;
        } else if characters[index] == '/' && characters.get(index + 1) == Some(&'/') {
            while index < characters.len() && characters[index] != '\n' {
                index += 1;
            }
        } else if characters[index] == '"' {
            index += 1;
            while index < characters.len() && characters[index] != '"' {
                if characters[index] == '\\' {
                    index += 1;
                }
                index += 1;
            }
            index += usize::from(index < characters.len());
        } else if characters[index].is_ascii_alphabetic() || characters[index] == '_' {
            let type_start = index;
            index += 1;
            while characters
                .get(index)
                .is_some_and(|character| character.is_ascii_alphanumeric() || *character == '_')
            {
                index += 1;
            }
            let type_name: String = characters[type_start..index].iter().collect();
            if !TYPE_NAMES.contains(&type_name.as_str()) {
                continue;
            }
            while characters
                .get(index)
                .is_some_and(|character| character.is_whitespace())
            {
                if characters[index] == '\n' {
                    line += 1;
                }
                index += 1;
            }
            let name_start = index;
            if !characters
                .get(index)
                .is_some_and(|character| character.is_ascii_alphabetic() || *character == '_')
            {
                continue;
            }
            index += 1;
            while characters
                .get(index)
                .is_some_and(|character| character.is_ascii_alphanumeric() || *character == '_')
            {
                index += 1;
            }
            symbols.push((
                characters[name_start..index].iter().collect(),
                type_name,
                line,
            ));
        } else {
            index += 1;
        }
    }
    symbols
}

pub fn completion_candidates(source: &str, prefix: &str) -> Vec<String> {
    let normalized_prefix = prefix.to_ascii_lowercase();
    let mut candidates: Vec<String> = TYPE_NAMES
        .into_iter()
        .chain(KEYWORDS)
        .chain(BUILTINS)
        .chain(CONVERSION_BUILTINS)
        .chain(DESIGNER_VARIABLES)
        .map(str::to_owned)
        .chain(
            declared_symbols(source)
                .into_iter()
                .map(|(name, _, _)| name),
        )
        .filter(|candidate| {
            candidate != prefix
                && candidate
                    .to_ascii_lowercase()
                    .starts_with(&normalized_prefix)
        })
        .collect();
    candidates.sort();
    candidates.dedup();
    candidates
}

fn format_tokens(line: &str) -> Vec<String> {
    let characters: Vec<char> = line.chars().collect();
    let mut tokens = Vec::new();
    let mut index = 0;
    while index < characters.len() {
        let character = characters[index];
        if character.is_whitespace() {
            index += 1;
        } else if character == '/' && characters.get(index + 1) == Some(&'/') {
            tokens.push(characters[index..].iter().collect());
            break;
        } else if character == '"' {
            let start = index;
            index += 1;
            while index < characters.len() {
                if characters[index] == '\\' {
                    index += 2;
                } else {
                    let closing_quote = characters[index] == '"';
                    index += 1;
                    if closing_quote {
                        break;
                    }
                }
            }
            tokens.push(
                characters[start..index.min(characters.len())]
                    .iter()
                    .collect(),
            );
        } else if character.is_ascii_alphabetic() || character == '_' {
            let start = index;
            index += 1;
            while characters
                .get(index)
                .is_some_and(|next| next.is_ascii_alphanumeric() || *next == '_')
            {
                index += 1;
            }
            tokens.push(characters[start..index].iter().collect());
        } else if character.is_ascii_digit() {
            let start = index;
            index += 1;
            while characters
                .get(index)
                .is_some_and(|next| next.is_ascii_digit())
            {
                index += 1;
            }
            if characters.get(index) == Some(&'.') {
                index += 1;
                while characters
                    .get(index)
                    .is_some_and(|next| next.is_ascii_digit())
                {
                    index += 1;
                }
            }
            tokens.push(characters[start..index].iter().collect());
        } else if matches!(
            (character, characters.get(index + 1)),
            ('&', Some('&'))
                | ('|', Some('|'))
                | ('<', Some('='))
                | ('>', Some('='))
                | ('=', Some('='))
                | ('!', Some('='))
        ) {
            tokens.push(characters[index..index + 2].iter().collect());
            index += 2;
        } else {
            tokens.push(character.to_string());
            index += 1;
        }
    }
    tokens
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn formats_source_without_touching_strings_or_comments() {
        assert_eq!(
            format_source("string label = \"a+b,  c\"; // keep  spacing\nreturn 0.5;"),
            "string label = \"a+b,  c\";\n// keep  spacing\nreturn 0.5;\n"
        );
    }

    #[test]
    fn extracts_symbols_and_completion_candidates() {
        let source = "float strength = 1.0; float2 uv = get_float2(\"$pos\");";
        assert_eq!(
            declared_symbols(source),
            vec![
                ("strength".into(), "float".into(), 1),
                ("uv".into(), "float2".into(), 1)
            ]
        );
        assert_eq!(
            completion_candidates(source, "st"),
            vec!["step", "strength", "string"]
        );
    }
}
