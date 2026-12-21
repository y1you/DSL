const MAX_DSL_SOURCE_BYTES: usize = 256 * 1024;

pub fn chat_completions_url(base_url: &str) -> Result<String, &'static str> {
    let normalized = base_url.trim().trim_end_matches('/');
    if normalized.is_empty() {
        return Err("Configure an Agent base URL first.");
    }
    if !normalized.starts_with("https://")
        && !normalized.starts_with("http://localhost")
        && !normalized.starts_with("http://127.0.0.1")
    {
        return Err("The Agent base URL must use HTTPS or a local HTTP address.");
    }
    Ok(format!("{normalized}/chat/completions"))
}

pub fn models_url(base_url: &str) -> Result<String, &'static str> {
    let chat_url = chat_completions_url(base_url)?;
    Ok(format!(
        "{}/models",
        chat_url.trim_end_matches("/chat/completions")
    ))
}

pub fn extract_dsl_source(response: &str) -> Option<String> {
    let lines: Vec<&str> = response.lines().collect();
    let mut blocks: Vec<(String, String)> = Vec::new();
    let mut index = 0;
    while index < lines.len() {
        let line = lines[index].trim();
        if !line.starts_with("```") {
            index += 1;
            continue;
        }
        let language = line[3..].trim().to_ascii_lowercase();
        let start = index + 1;
        index += 1;
        while index < lines.len() && lines[index].trim() != "```" {
            index += 1;
        }
        if index == lines.len() {
            return None;
        }
        blocks.push((language, lines[start..index].join("\n").trim().to_owned()));
        index += 1;
    }
    if blocks.len() != 1 || blocks[0].0 != "dsl" || blocks[0].1.is_empty() {
        return None;
    }
    (blocks[0].1.as_bytes().len() <= MAX_DSL_SOURCE_BYTES).then(|| blocks.remove(0).1)
}

pub fn texture_sample_slots(source: &str) -> Vec<u32> {
    let mut result = Vec::new();
    let chars: Vec<char> = source.chars().collect();
    let mut index = 0;
    while index < chars.len() {
        if chars[index] == '/' && chars.get(index + 1) == Some(&'/') {
            while index < chars.len() && chars[index] != '\n' {
                index += 1;
            }
            continue;
        }
        if chars[index] == '"' {
            skip_string(&chars, &mut index);
            continue;
        }
        let name_start = index;
        if !(chars[index].is_ascii_alphabetic() || chars[index] == '_') {
            index += 1;
            continue;
        }
        index += 1;
        while chars
            .get(index)
            .is_some_and(|c| c.is_ascii_alphanumeric() || *c == '_')
        {
            index += 1;
        }
        let name: String = chars[name_start..index].iter().collect();
        if name != "sample_gray" && name != "sample_color" {
            continue;
        }
        while chars.get(index).is_some_and(|c| c.is_whitespace()) {
            index += 1;
        }
        if chars.get(index) != Some(&'(') {
            continue;
        }
        let Some(close) = matching_paren(&chars, index) else {
            continue;
        };
        let args = split_arguments(&chars[index + 1..close]);
        if args.len() >= 2 {
            let value: String = args[1].iter().collect();
            if let Ok(slot) = value.trim().parse::<u32>() {
                result.push(slot);
            }
        }
        index = close + 1;
    }
    result.sort_unstable();
    result.dedup();
    result
}

pub fn texture_slot_assumption_line(source: &str) -> Option<String> {
    source
        .lines()
        .next()
        .filter(|line| line.starts_with("// Agent texture slots:"))
        .map(str::to_owned)
}

pub fn missing_texture_slot_assumptions(source: &str, new_slots: &[u32]) -> Vec<u32> {
    let line = texture_slot_assumption_line(source).unwrap_or_default();
    let mut documented = Vec::new();
    let chars: Vec<char> = line.chars().collect();
    for index in 0..chars.len() {
        if chars[index].is_ascii_digit() {
            let start = index;
            let mut end = index + 1;
            while chars.get(end).is_some_and(|c| c.is_ascii_digit()) {
                end += 1;
            }
            while chars.get(end).is_some_and(|c| c.is_whitespace()) {
                end += 1;
            }
            if chars.get(end) == Some(&'=') {
                if let Ok(value) = chars[start..end].iter().collect::<String>().trim().parse() {
                    documented.push(value);
                }
            }
        }
    }
    let mut missing: Vec<u32> = new_slots
        .iter()
        .copied()
        .filter(|slot| !documented.contains(slot))
        .collect();
    missing.sort_unstable();
    missing.dedup();
    missing
}

fn skip_string(chars: &[char], index: &mut usize) {
    *index += 1;
    while *index < chars.len() {
        if chars[*index] == '\\' {
            *index += 2;
        } else if chars[*index] == '"' {
            *index += 1;
            break;
        } else {
            *index += 1;
        }
    }
}

fn matching_paren(chars: &[char], open: usize) -> Option<usize> {
    let mut depth = 0;
    let mut index = open;
    while index < chars.len() {
        if chars[index] == '"' {
            skip_string(chars, &mut index);
            continue;
        }
        if chars[index] == '/' && chars.get(index + 1) == Some(&'/') {
            while index < chars.len() && chars[index] != '\n' {
                index += 1;
            }
            continue;
        }
        match chars[index] {
            '(' => depth += 1,
            ')' => {
                depth -= 1;
                if depth == 0 {
                    return Some(index);
                }
            }
            _ => {}
        }
        index += 1;
    }
    None
}

fn split_arguments(chars: &[char]) -> Vec<&[char]> {
    let mut result = Vec::new();
    let mut start = 0;
    let mut depth = 0;
    let mut index = 0;
    while index < chars.len() {
        if chars[index] == '"' {
            skip_string(chars, &mut index);
            continue;
        }
        match chars[index] {
            '(' | '[' => depth += 1,
            ')' | ']' => depth -= 1,
            ',' if depth == 0 => {
                result.push(&chars[start..index]);
                start = index + 1;
            }
            _ => {}
        }
        index += 1;
    }
    result.push(&chars[start..]);
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn validates_urls_and_extracts_one_dsl_block() {
        assert_eq!(
            chat_completions_url(" https://example.test/v1/ ").unwrap(),
            "https://example.test/v1/chat/completions"
        );
        assert_eq!(
            extract_dsl_source("answer\n```DSL\nreturn 1.0;\n```").unwrap(),
            "return 1.0;"
        );
        assert!(extract_dsl_source("```dsl\na\n```\n```dsl\nb\n```").is_none());
    }

    #[test]
    fn scans_sample_slots_without_comments_or_strings() {
        assert_eq!(texture_sample_slots("// sample_gray(uv, 9, 0)\nsample_color(f(1), 2, 0);\nstring x=\"sample_gray(uv, 8, 0)\";"), vec![2]);
        assert_eq!(
            missing_texture_slot_assumptions("// Agent texture slots: 2=color", &[2, 3]),
            vec![3]
        );
    }
}
