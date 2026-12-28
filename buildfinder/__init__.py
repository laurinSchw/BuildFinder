"""Build finder: searches the strongest Path of Exile 2 build for a skill.

Layers, from the inside out:

    model      immutable description of a build (no game knowledge)
    treegraph  graph algorithms on the passive tree
    realism    corrects what Path of Building counts too generously
    evaluator  build -> verdict, cached, optionally on several processes
    search     the optimiser, talks only to an evaluator and to game data
    engine     the only layer that knows Path of Building
"""

__version__ = "2.0.0"
