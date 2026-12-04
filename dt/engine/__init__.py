"""Estimation and, later, simulation.

The split below is not organisational tidiness. Estimation solves an inverse
problem — infer today's demand from published observations — and it can be checked
against measured truth at 1,279 stations. Simulation would solve a forward problem
— what happens under an assumption — and has no truth to check against, only
internal consistency. They share the roster and the pure functions; they must not
share the calibration story, and they must never share a confidence claim.
"""
