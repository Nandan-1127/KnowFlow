"""Print the LangGraph StateGraph as Mermaid (for the README). Run from backend/: python -m scripts.print_graph"""

from app.services.graph.build import compile_graph

if __name__ == "__main__":
    print(compile_graph().get_graph().draw_mermaid())
