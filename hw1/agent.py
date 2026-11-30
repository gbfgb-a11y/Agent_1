from typing import TypedDict, Annotated, Literal
import operator
from langgraph.graph import StateGraph, START, END
from langgraph.prebuilt import ToolNode
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from tools import *
from logger import TrajectoryLogger
from safety import LoopDetector

 
# ── State ────────────────────────────────────────────────────────

class AgentResponse(BaseModel):
    answer: str = Field(description="Final answer to the user")
    confidence: float = Field(ge=0, le=1)
    sources: list[str] = Field(
        description="Tools or information sources used"
    )
class AgentState(TypedDict):
    messages: Annotated[list, operator.add]
    step_count: int
    final_response: AgentResponse|None
 
# ── LLM з tools ──────────────────────────────────────────────────
load_dotenv()
api_key = os.getenv('OPENROUTER_API_KEY')
llm = ChatOpenAI(model="openai/gpt-6-luna", temperature=0.1, api_key=api_key, base_url="https://openrouter.ai/api/v1")
llm_with_structured_output = llm.with_structured_output(AgentResponse)
logger = TrajectoryLogger()
loop_d = LoopDetector(max_repeats=3)
 
# Список ваших tools (з Завдання 1)
tools = [add_task, get_all_tasks, delete_task_by_id, update_task_by_id]  # Додайте всі ваші tools
llm_with_tools = llm.bind_tools(tools)

def messages_to_text(messages):
    result = []

    for msg in messages:
        if isinstance(msg, HumanMessage):
            role = "USER"
        elif isinstance(msg, AIMessage):
            role = "AGENT"
        elif isinstance(msg, ToolMessage):
            role = f"TOOL ({msg.name})"
        else:
            role = msg.__class__.__name__

        content = msg.content

        if isinstance(content, str):
            result.append(f"{role}: {content}")
        else:
            result.append(f"{role}: {str(content)}")

    return "\n".join(result)
# ── Вузол agent ──────────────────────────────────────────────────
def agent_node(state: AgentState) -> dict:
    """LLM приймає рішення: викликати tool чи відповісти."""

    input_data = messages_to_text(state['messages'])
    response = llm_with_tools.invoke(state['messages'])
    result = {
        'messages': [response],
        'step_count': state.get('step_count', 0) + 1,
    }

    if not response.tool_calls:
        structured_response = llm_with_structured_output.invoke(
            state['messages'] + [response]
        )
        result['final_response'] = structured_response


    # tool calls extracting
    tool_calls = [
        {
            'call_name': call['name'],
            'args': call['args']
        }
        for call in response.tool_calls
    ]

    # loop detector:
    loop_detected = False
    for call in response.tool_calls:
        if loop_d.check(tool_name=call['name'], args=call['args']):
            loop_detected = True
            break
    if loop_detected:
        stop_message = AIMessage(
            content="Замкнутий цикл. Повторювальні виклики інструментів прервано."
        )
        logger.log_step(
            step_num=len(logger.steps)+1,
            node='agent',
            input_data=input_data,
            output_data=stop_message,
            tool_calls=tool_calls
        )
        return {
            "messages": stop_message,
            "step_count": state.get('step_count', 0) + 1
        }

    # regular logging
    logger.log_step(
        step_num=len(logger.steps)+1,
        node="agent",
        input_data=input_data,
        output_data=response.content or "Tool call requested",
        tool_calls=tool_calls
    )

    return result

# ── Router ───────────────────────────────────────────────────────
def should_continue(state: AgentState):
    """Якщо LLM повернув tool_calls → tools, інакше → end."""
    last_msg = state['messages'][-1]
    if state['step_count'] >= 10:
        return END
    if last_msg.tool_calls:
        return 'tools'
    return END
 
# ── Граф ─────────────────────────────────────────────────────────
graph = StateGraph(AgentState)
graph.add_node('agent', agent_node)
graph.add_node('tools', ToolNode(tools))
 
graph.add_edge(START, 'agent')
graph.add_conditional_edges('agent', should_continue)
graph.add_edge('tools', 'agent')  # після tools → назад до agent
 
app = graph.compile()
 
# ── Запуск ───────────────────────────────────────────────────────
#result = app.invoke({
#    'messages': [HumanMessage(content='Яка погода у Києві на 3 дні?')],
#    'step_count': 0,
#    'agent_response':None
#})
 
# Фінальна відповідь:
#print(result['final_response'].answer, ' | confidence: ', result['final_response'].confidence)