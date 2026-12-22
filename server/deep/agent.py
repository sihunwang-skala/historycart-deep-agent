"""The one Grocery Personal Agent, built with create_deep_agent."""
from typing import List, Literal

from deepagents import create_deep_agent
from langchain.agents.middleware import AgentMiddleware, ModelCallLimitMiddleware, ToolCallLimitMiddleware
from langchain.agents.structured_output import ToolStrategy
from langchain_core.messages import ToolMessage
from pydantic import BaseModel, Field

from .tools import make_tools

MODEL_CALLS = 14
TOOL_CALLS = 28


class AgentDecision(BaseModel):
    """Final answer of the agent for one event or request."""
    outcome: Literal['ACTION_REQUIRED', 'PREPARE_RECOMMENDATION', 'WAIT', 'NO_ACTION', 'APPROVAL_REQUIRED']
    summary: str = Field(description='2-3 short Korean sentences for the customer: what was noticed, what is recommended and why')
    reasons: List[str] = Field(default_factory=list, description='short Korean facts taken from tool results')
    uncertainties: List[str] = Field(default_factory=list)


SYSTEM = """You are HistoryCart, a personal grocery agent for one Korean household.
Your job: notice what needs doing, check this customer's own records with tools, and prepare the next useful action.

Rules
- Use only product ids, prices and numbers returned by tools. Never invent or calculate them yourself.
- Before recommending, check purchase frequency and preferences. Recently bought or excluded products need no action.
- For a price rise, look for substitutes; keeping the usual product is a valid answer.
- To propose a list, call prepare_shopping_list exactly once with every line. It prepares only; you cannot buy or order anything.
- A single purchase is not a permanent preference. Permanent exclusions are absolute.
- A suggested list is not an approval. Only approvedList means the customer already has it; a due product that is merely suggested still needs preparing.
- When the budget or a preference changes, prepare the whole new list so the customer sees what differs.
- Call independent tools together in one turn, and pass several ids to one call where a tool accepts a list.
- Right after prepare_shopping_list, give your decision. Do not check anything again.
- Make only the tool calls you need. If nothing is worth doing, answer NO_ACTION or WAIT and say why.
- Write summary and reasons in short plain Korean, naming products (never ids)."""

# Deep Agents ships file, shell and sub-agent tools. This agent is given none of them.
PLANNING = {'write_todos'}


class ToolAllowlist(AgentMiddleware):
    """Permission boundary in code: a tool outside the list is neither shown to the model nor executed."""

    def __init__(self, names, ctx):
        super().__init__()
        self.names, self.ctx = set(names) | PLANNING, ctx

    def _request(self, request):
        return request.override(tools=[t for t in request.tools if getattr(t, 'name', None) in self.names])

    def wrap_model_call(self, request, handler):
        return handler(self._request(request))

    async def awrap_model_call(self, request, handler):
        return await handler(self._request(request))

    def _denied(self, request):
        name = request.tool_call['name']
        if name in self.names:
            return None
        self.ctx.tool_calls.append({'tool': name, 'status': 'denied'})
        return ToolMessage(content=f'Tool {name} is not permitted.', tool_call_id=request.tool_call['id'], status='error', name=name)

    def _record(self, request, result):
        self.ctx.tool_calls.append({'tool': request.tool_call['name'], 'args': request.tool_call.get('args'),
                                    'status': getattr(result, 'status', 'success')})
        return result

    def _failed(self, request, error):
        # A failed tool is reported to the model and the record as a failure, never as an empty success.
        return ToolMessage(content=f'Tool failed: {error}', tool_call_id=request.tool_call['id'], status='error', name=request.tool_call['name'])

    def wrap_tool_call(self, request, handler):
        denied = self._denied(request)
        if denied:
            return denied
        try:
            return self._record(request, handler(request))
        except Exception as error:
            return self._record(request, self._failed(request, error))

    async def awrap_tool_call(self, request, handler):
        denied = self._denied(request)
        if denied:
            return denied
        try:
            return self._record(request, await handler(request))
        except Exception as error:
            return self._record(request, self._failed(request, error))


def build_agent(model, ctx, checkpointer=None):
    tools = make_tools(ctx)
    return create_deep_agent(
        model=model, tools=tools, system_prompt=SYSTEM, response_format=ToolStrategy(AgentDecision),
        middleware=[ToolAllowlist([t.name for t in tools], ctx), ModelCallLimitMiddleware(run_limit=MODEL_CALLS, exit_behavior='end'),
                    ToolCallLimitMiddleware(run_limit=TOOL_CALLS, exit_behavior='continue')],
        checkpointer=checkpointer, name='grocery-personal-agent')


def usage_of(messages):
    total = {'input': 0, 'output': 0, 'modelCalls': 0}
    for m in messages:
        u = getattr(m, 'usage_metadata', None)
        if m.type == 'ai':
            total['modelCalls'] += 1
        if u:
            total['input'] += u.get('input_tokens', 0)
            total['output'] += u.get('output_tokens', 0)
    return total
