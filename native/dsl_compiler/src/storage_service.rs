use serde_json::{Map, Value};

const PREFIX: &str = "DSL_SOURCE_V1:";

pub fn decode_state_json(description: &str) -> Option<String> {
    let payload = description.strip_prefix(PREFIX)?;
    let value: Value = serde_json::from_str(payload).ok()?;
    let object = value.as_object()?;
    if !object.get("source").is_some_and(Value::is_string) {
        return None;
    }

    let mut state = Map::new();
    state.insert("source".to_owned(), object["source"].clone());
    if object
        .get("last_successful_source")
        .is_some_and(Value::is_string)
    {
        state.insert(
            "last_successful_source".to_owned(),
            object["last_successful_source"].clone(),
        );
    }
    if object.get("last_graph_ir").is_some_and(Value::is_object) {
        state.insert("last_graph_ir".to_owned(), object["last_graph_ir"].clone());
    }
    if valid_object_map(object.get("node_map")) {
        state.insert("node_map".to_owned(), object["node_map"].clone());
    }
    if valid_agent_session(object.get("agent_session")) {
        state.insert("agent_session".to_owned(), object["agent_session"].clone());
    }
    if valid_agent_history(object.get("agent_history")) {
        state.insert("agent_history".to_owned(), object["agent_history"].clone());
    }
    serde_json::to_string(&Value::Object(state)).ok()
}

fn valid_object_map(value: Option<&Value>) -> bool {
    value.is_some_and(|value| {
        value
            .as_object()
            .is_some_and(|object| object.values().all(Value::is_object))
    })
}

fn valid_agent_session(value: Option<&Value>) -> bool {
    value.is_some_and(|value| {
        value.as_array().is_some_and(|messages| {
            messages.iter().all(|message| {
                let Some(message) = message.as_object() else {
                    return false;
                };
                message.get("role").is_some_and(Value::is_string)
                    && message.get("content").is_some_and(Value::is_string)
                    && message.get("style").is_some_and(Value::is_string)
            })
        })
    })
}

fn valid_agent_history(value: Option<&Value>) -> bool {
    value.is_some_and(|value| {
        value.as_array().is_some_and(|messages| {
            messages.iter().all(|message| {
                let Some(message) = message.as_object() else {
                    return false;
                };
                message
                    .get("role")
                    .and_then(Value::as_str)
                    .is_some_and(|role| role == "user" || role == "assistant")
                    && message.get("content").is_some_and(Value::is_string)
            })
        })
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn filters_invalid_optional_state_fields() {
        let result = decode_state_json(r#"DSL_SOURCE_V1:{"source":"return 1;","node_map":[],"agent_history":[{"role":"system","content":"x"}],"last_graph_ir":{"output":1}}"#).unwrap();
        let value: Value = serde_json::from_str(&result).unwrap();
        assert_eq!(
            value,
            serde_json::json!({"source":"return 1;","last_graph_ir":{"output":1}})
        );
    }
}
