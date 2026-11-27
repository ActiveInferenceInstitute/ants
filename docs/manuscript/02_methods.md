# Methods

The environment uses a 40 by 40 grid. An agent observes a three by three focal neighborhood with ten possible pheromone levels per cell and selects among nine possible displacements, including remaining in place [@parameters]. A returning agent follows its stored path back and deposits pheromone. The environment probabilistically decays nonzero levels, enabling indirect coordination between agents without a central policy controller [@implementation].

At each exploratory step the implementation rebuilds local observation likelihoods. The MDP updates state beliefs using the previous action, scores possible next actions through its expected-free-energy calculation, and samples from the resulting action distribution. Preferences and the stay/reverse priors affect the action probabilities. The GNN document states the likelihood, transitions, log preferences, initial-state prior, and habit prior for checking against code [@gnn].
