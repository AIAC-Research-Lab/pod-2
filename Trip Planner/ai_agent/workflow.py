"""LangGraph construction and conditional routing for trip planning."""

from functools import partial

from langgraph.graph import END, START, StateGraph

from .groq_client import GroqClient
from .nodes import (
    bind_groq_nodes,
    estimate_costs_node,
    final_result_node,
    mock_travel_data_node,
    planning_node,
    validate_trip_information_node,
)
from .schemas import AgentInput, AgentOutput, AgentState
from .tools.mock_providers import TravelDataProvider
from .tools.travel_tools_provider import TravelToolsProvider


def _after_understanding(state: AgentState) -> str:
    if state.get("status") in {"error", "invalid_request", "needs_clarification"}:
        return "final_result"
    if state.get("structured_trip_request") is not None:
        return "validate_trip_information"
    return "extract_trip_information"


def _after_validation(state: AgentState) -> str:
    return "planning" if state.get("status") == "ready" else "final_result"


def _after_extraction(state: AgentState) -> str:
    return (
        "final_result"
        if state.get("status") in {"error", "needs_clarification"}
        else "validate_trip_information"
    )


def _after_mock_data(state: AgentState) -> str:
    return (
        "generate_itinerary"
        if state.get("status") in {"ready", "partial"}
        else "final_result"
    )


def _after_itinerary(state: AgentState) -> str:
    return "estimate_costs" if state.get("itinerary") else "final_result"


def build_travel_planner_graph(
    groq_client: GroqClient | None = None,
    providers: TravelDataProvider | None = None,
):
    """Build a non-persistent graph; active-trip context is passed per invocation."""
    client = groq_client if groq_client is not None else GroqClient()
    travel_providers = providers if providers is not None else TravelToolsProvider()
    understand_node, extraction_node, itinerary_node = bind_groq_nodes(client)

    builder = StateGraph(
        AgentState,
        input_schema=AgentInput,
        output_schema=AgentOutput,
    )
    builder.add_node("understand_request", understand_node)
    builder.add_node("extract_trip_information", extraction_node)
    builder.add_node("validate_trip_information", validate_trip_information_node)
    builder.add_node("planning", planning_node)
    builder.add_node(
        "mock_travel_data",
        partial(mock_travel_data_node, providers=travel_providers),
    )
    builder.add_node("generate_itinerary", itinerary_node)
    builder.add_node("estimate_costs", estimate_costs_node)
    builder.add_node("final_result", final_result_node)

    builder.add_edge(START, "understand_request")
    builder.add_conditional_edges(
        "understand_request",
        _after_understanding,
        {
            "extract_trip_information": "extract_trip_information",
            "validate_trip_information": "validate_trip_information",
            "final_result": "final_result",
        },
    )
    builder.add_conditional_edges(
        "extract_trip_information",
        _after_extraction,
        {
            "validate_trip_information": "validate_trip_information",
            "final_result": "final_result",
        },
    )
    builder.add_conditional_edges(
        "validate_trip_information",
        _after_validation,
        {"planning": "planning", "final_result": "final_result"},
    )
    builder.add_edge("planning", "mock_travel_data")
    builder.add_conditional_edges(
        "mock_travel_data",
        _after_mock_data,
        {
            "generate_itinerary": "generate_itinerary",
            "final_result": "final_result",
        },
    )
    builder.add_conditional_edges(
        "generate_itinerary",
        _after_itinerary,
        {"estimate_costs": "estimate_costs", "final_result": "final_result"},
    )
    builder.add_edge("estimate_costs", "final_result")
    builder.add_edge("final_result", END)
    return builder.compile()
