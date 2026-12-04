# Original Football-AI API recovery index

The architecture database records these contracts. A function name identifies a recovery lead. See the original API contracts, React consumers, and manual tests under files/research and src.

| Route | Original Python function | Recorded behavior |
|---|---|---|
| GET /health | health_check | Health check endpoint. |
| POST /api/v1/chat | chat | Main chat endpoint. User asks natural language question, gets AI response. |
| GET /api/v1/teams | list_teams | List teams with optional filtering. |
| GET /api/v1/teams/{team_id} | get_team | Get team by ID. |
| GET /api/v1/teams/{team_id}/squad | get_team_squad | Get team's player squad. |
| GET /api/v1/teams/{team_id}/fixtures | get_team_fixtures | Get team's upcoming fixtures. |
| GET /api/v1/teams/{team_id}/results | get_team_results | Get team's recent results. |
| GET /api/v1/players | list_players | List players with optional filtering. |
| GET /api/v1/players/{player_id} | get_player | Get player by ID. |
| GET /api/v1/players/{player_id}/stats | get_player_stats | Get player statistics. |
| GET /api/v1/players/search | search_players | Search players by name. |
| GET /api/v1/games | list_games | List games with optional filtering. |
| GET /api/v1/games/live | get_live_games | Get currently live games. |
| GET /api/v1/games/today | get_today_games | Get today's games. |
| GET /api/v1/games/upcoming | get_upcoming_games | Get upcoming games. |
| GET /api/v1/games/{game_id} | get_game | Get game by ID with events. |
| GET /api/v1/injuries | list_injuries | List injuries with optional filtering. |
| GET /api/v1/injuries/active | get_active_injuries | Get all active injuries. |
| GET /api/v1/injuries/team/{team_id} | get_team_injuries | Get injuries for a specific team. |
| GET /api/v1/transfers | list_transfers | List transfers with optional filtering. |
| GET /api/v1/transfers/recent | get_recent_transfers | Get recent completed transfers. |
| GET /api/v1/transfers/rumors | get_transfer_rumors | Get transfer rumors. |
| GET /api/v1/transfers/team/{team_id} | get_team_transfers | Get transfers for a specific team. |
| GET /api/v1/standings/{league} | get_standings | Get league standings. |
| GET /api/v1/legends | list_legends | List club legends with optional team filtering. |
| GET /api/v1/legends/{legend_id} | get_legend | Get legend by ID. |
| GET /api/v1/legends/search/{query} | search_legends | Search legends by name. |
| GET /api/v1/teams/{team_id}/legends | get_team_legends | Get all legends for a team. |
| GET /api/v1/teams/{team_id}/identity | get_team_identity | Get club identity/personality. |
| GET /api/v1/teams/{team_id}/moments | get_team_moments | Get iconic moments for a club. |
| GET /api/v1/teams/{team_id}/rivalries | get_team_rivalries | Get rivalries for a club. |
| GET /api/v1/teams/{team_id}/mood | get_team_mood | Get current mood for a club. |
| GET /api/v1/teams/{team_id}/personality | get_team_full_personality | Get complete club personality (identity + mood + rivalries + moments). |
| GET /api/v1/clubs | list_clubs | List available club personas (simplified format for frontend). |
| GET /api/v1/personas | list_personas | List all available fan personas with their current mood. |
| GET /api/v1/derby/{city} | get_city_derby | Get derby information for a city. |
| GET /api/v1/banter/{team1}/{team2} | get_banter | Get banter between two rival clubs. |
| GET /api/v1/search | search | Search players by name. |
| GET /api/v1/admin/stats | get_db_stats | Get database statistics. |
| GET /api/v1/analytics | get_analytics | Get query analytics summary. |
| GET /api/v1/analytics/recent | get_recent_analytics | Get recent queries for debugging. |
| GET /api/v1/analytics/hot | get_hot_analytics | Get most common query patterns. |
| GET /kg-viewer | kg_viewer | Serve the Knowledge Graph visualization page. |
| GET /api/v1/graph | get_full_graph | Get full Knowledge Graph in vis.js format. |
| GET /api/v1/graph/subgraph/{node_id} | get_subgraph | Get subgraph centered on a specific node. |
| GET /api/v1/graph/team/{team_id} | get_team_graph | Get subgraph for a team by team ID. |
| POST /api/v1/predict | predict_match | Generate match prediction using manual data. |
| POST /api/v1/predict/live | predict_match_live | Generate match prediction using LIVE data from external APIs. |
| GET /api/v1/predict/patterns | get_prediction_patterns | Get all validated Third Knowledge patterns used by the predictor. |
| GET /api/v1/predict/context/{home_team}/{away_team} | get_match_context | Get live match context without generating a full prediction. |
| GET /api/v1/teams/{team_id}/insights | get_team_insights | BRIDGE: Get predictor insights for a fan app team. |
| GET /api/v1/match/preview/{home_team_id}/{away_team_id} | get_match_preview | BRIDGE: Combined fan context + predictor analysis for a match. |
| GET /api/v1/derby/check/{team1_id}/{team2_id} | check_derby | BRIDGE: Check if two teams have a derby rivalry. |
| GET /api/v1/admin/gaps | get_implementation_gaps | Get current implementation gap status. |
| POST /api/v1/admin/gaps/{gap_id}/status | update_gap_status | Update status of an implementation gap. |
| GET /api/v1/admin/security | get_security_metrics | Get security metrics - injection attempts, session states, etc. |
| GET /api/v1/metrics | get_system_metrics | Get system metrics - response times, API costs, cache stats. |
| GET /api/v1/on-this-day | get_on_this_day | Get historic moments matching today's MM-DD (or specified date). |
| GET /api/v1/trivia | get_trivia_question | Get a random trivia question. |
| POST /api/v1/trivia/check | check_trivia_answer | Check answer for a trivia question. |
| GET /api/v1/trivia/stats | get_trivia_stats | Get trivia statistics. |
| POST /api/v1/legends/{legend_id}/tell-story | tell_legend_story | Generate AI narrative about a legend. |
| GET /api/v1/legends/compare | compare_legends | Compare two legends across eras. |
| POST /api/v1/teams/{team_id}/match-result | record_match_result | Record match result and auto-update team mood. |

The public frontend history contains three commits. The downloaded databases, backup listings, and implementation notes supply contracts, persisted research and code excerpts. Full persona bridge, live provider, unified graph, and original behavioral tests remain missing. The nineteenth graph persona is The Analyst. The graph records the M23 Derby.

Recent-form mood uses the documented points formula. The record-match-result endpoint separately describes win +0.2, derby win +0.4, draw 0, loss -0.2 and Rival L +0.1. Its interaction with chat and the meaning of Rival L remain unverified. Show table position as a cited fact.
