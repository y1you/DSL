pub fn identifier_ranges(source: &str, identifier: &str) -> Vec<(usize, usize)> {
    if !is_identifier(identifier, true) {
        return Vec::new();
    }
    let chars: Vec<char> = source.chars().collect();
    let mut ranges = Vec::new();
    let mut index = 0;
    let mut utf16_offset = 0;
    while index < chars.len() {
        if skip_non_code(&chars, &mut index, &mut utf16_offset) {
            continue;
        }
        if chars[index].is_ascii_alphabetic() || chars[index] == '_' || chars[index] == '$' {
            let start = utf16_offset;
            let name_start = index;
            while chars.get(index).is_some_and(|character| {
                character.is_ascii_alphanumeric() || *character == '_' || *character == '$'
            }) {
                utf16_offset += chars[index].len_utf16();
                index += 1;
            }
            let name: String = chars[name_start..index].iter().collect();
            if name == identifier {
                ranges.push((start, utf16_offset - start));
            }
            continue;
        }
        utf16_offset += chars[index].len_utf16();
        index += 1;
    }
    ranges
}

pub fn matching_bracket(source: &str, start_utf16: usize) -> Option<usize> {
    let chars: Vec<char> = source.chars().collect();
    let mut positions = Vec::with_capacity(chars.len());
    let mut offset = 0;
    for character in &chars {
        positions.push(offset);
        offset += character.len_utf16();
    }
    let start = positions
        .iter()
        .position(|position| *position == start_utf16)?;
    let (bracket, matching, direction) = match chars[start] {
        '(' => ('(', ')', 1isize),
        '[' => ('[', ']', 1),
        '{' => ('{', '}', 1),
        ')' => (')', '(', -1),
        ']' => (']', '[', -1),
        '}' => ('}', '{', -1),
        _ => return None,
    };
    let mut depth = 0;
    let mut index = start as isize;
    while index >= 0 && (index as usize) < chars.len() {
        let current = index as usize;
        if !is_code_index(&chars, current) {
            index += direction;
            continue;
        }
        if chars[current] == bracket {
            depth += 1;
        }
        if chars[current] == matching {
            depth -= 1;
            if depth == 0 {
                return positions.get(current).copied();
            }
        }
        index += direction;
    }
    None
}

pub fn is_identifier(value: &str, allow_dollar: bool) -> bool {
    let mut characters = value.chars();
    let Some(first) = characters.next() else {
        return false;
    };
    (first.is_ascii_alphabetic() || first == '_' || (allow_dollar && first == '$'))
        && characters.all(|character| {
            character.is_ascii_alphanumeric()
                || character == '_'
                || (allow_dollar && character == '$')
        })
}

fn skip_non_code(chars: &[char], index: &mut usize, utf16_offset: &mut usize) -> bool {
    if chars[*index] == '"' {
        advance(chars, index, utf16_offset);
        while *index < chars.len() {
            let escaped = chars[*index] == '\\';
            advance(chars, index, utf16_offset);
            if escaped && *index < chars.len() {
                advance(chars, index, utf16_offset);
            } else if !escaped && chars.get(index.saturating_sub(1)) == Some(&'"') {
                break;
            }
        }
        return true;
    }
    if chars[*index] == '/' && chars.get(*index + 1) == Some(&'/') {
        while *index < chars.len() && chars[*index] != '\n' {
            advance(chars, index, utf16_offset);
        }
        return true;
    }
    if chars[*index] == '/' && chars.get(*index + 1) == Some(&'*') {
        advance(chars, index, utf16_offset);
        advance(chars, index, utf16_offset);
        while *index < chars.len() {
            let closes = chars[*index] == '*' && chars.get(*index + 1) == Some(&'/');
            advance(chars, index, utf16_offset);
            if closes {
                advance(chars, index, utf16_offset);
                break;
            }
        }
        return true;
    }
    false
}

fn advance(chars: &[char], index: &mut usize, utf16_offset: &mut usize) {
    *utf16_offset += chars[*index].len_utf16();
    *index += 1;
}

fn is_code_index(chars: &[char], probe: usize) -> bool {
    let mut index = 0;
    let mut offset = 0;
    while index < chars.len() {
        if index == probe {
            return true;
        }
        if skip_non_code(chars, &mut index, &mut offset) {
            if probe < index {
                return false;
            }
            continue;
        }
        index += 1;
    }
    false
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn finds_code_identifiers_using_utf16_offsets() {
        let source =
            "// 中文 value\nstring text = \"value\";\nfloat value = 1.0;\nvalue = value + 1.0;";
        assert_eq!(
            identifier_ranges(source, "value"),
            vec![(41, 5), (54, 5), (62, 5)]
        );
    }

    #[test]
    fn matches_brackets_without_counting_comments_or_strings() {
        assert_eq!(matching_bracket("foo(\" ) \" /* ) */ + (x))", 3), Some(23));
    }
}
