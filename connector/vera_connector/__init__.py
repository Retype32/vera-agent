"""Vera as a set of tools for an assistant such as Claude, over the Model Context Protocol.

This package is apart from `vera` on purpose. Vera on its own sends nothing anywhere.
An assistant that uses these tools may run on somebody else's computer, and whatever a
tool returns goes to it. So the connector is installed separately, returns as little as
answers the question, and writes down everything it returned.
"""
