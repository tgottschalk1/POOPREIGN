#include "poopreign/event_director.hpp"
#include <algorithm>
#include <cmath>
#include <format>
#include <sstream>
#include <stdexcept>
#include <utility>

namespace nbl::poopreign::events {
namespace {
double Number(const nlohmann::json& j,const char* key,double low,double high) {
    const auto& v=j.at(key);
    if(!v.is_number() || v.is_boolean())throw std::runtime_error(std::string(key)+" must be numeric");
    const double x=v.get<double>();
    if(!std::isfinite(x) || x<low || x>high)throw std::runtime_error(std::string(key)+" out of range");
    return x;
}
int Integer(const nlohmann::json& j,const char* key,int low,int high) {
    const auto& v=j.at(key);
    if(!v.is_number_integer() || v.is_boolean())throw std::runtime_error(std::string(key)+" must be an integer");
    return int(Number(j,key,low,high));
}
}
EventDirector::EventDirector(uint64_t entropy):random_(entropy) {}
void EventDirector::Configure(const nlohmann::json& document) {
    if(!active_.empty())throw std::runtime_error("Finish the active invasion before reloading definitions");
    if(document.at("schema")!=1 || !document.at("enabled").is_boolean())throw std::runtime_error("Unsupported invasion schema");
    std::vector<Rule> rules;
    std::set<std::pair<int,int>> keys;
    for(const auto& r:document.at("schedule")) {
        Rule rule{Integer(r,"min_loop",1,100000),Integer(r,"day",1,2),
                  Number(r,"interval_min_s",10,3600),Number(r,"interval_max_s",10,3600),Number(r,"chance",0,1)};
        if(rule.min>rule.max || !keys.emplace(rule.loop,rule.day).second)throw std::runtime_error("Invalid/duplicate event schedule");
        rules.push_back(rule);
    }
    if(!keys.contains({1,1}) || !keys.contains({1,2}))throw std::runtime_error("Both days need a loop-1 schedule");
    const auto& p=document.at("policy");
    const double first=Number(p,"first_check_s",0,3600),cooldown=Number(p,"global_cooldown_s",0,3600);
    const double pity=Number(p,"failed_check_bonus",0,1),cap=Number(p,"max_check_chance",0,1);
    const int max= Integer(p,"max_events_per_expedition",1,100),perDay=Integer(p,"max_events_per_day",1,100);
    std::set<std::string> ids;
    for(const auto& e:document.at("entries")) {
        const auto id=e.at("id").get<std::string>();
        if(!id.starts_with("invasion.") || !ids.insert(id).second || !e.at("enabled").is_boolean())throw std::runtime_error("Invalid/duplicate invasion ID");
        const auto status=e.at("status").get<std::string>();
        if(status!="DRAFT" && status!="READY" && status!="SHELVED")throw std::runtime_error("Unknown invasion status");
        Number(e,"weight",0.001,100000);Integer(e,"min_loop",1,100000);Integer(e,"max_loop",0,100000);
        Integer(e,"max_per_expedition",1,100);Number(e,"cooldown_s",0,86400);Number(e,"timeout_s",30,3600);
        if(e.at("days").empty())throw std::runtime_error("Invasion needs an eligible day");
        for(const auto& day:e.at("days"))if(!day.is_number_integer() || (day!=1 && day!=2))throw std::runtime_error("Invalid invasion day");
        if(e.at("max_loop").get<int>() && e.at("max_loop").get<int>()<e.at("min_loop").get<int>())throw std::runtime_error("Invalid invasion loop range");
        if(e.at("enabled").get<bool>() && status!="READY")throw std::runtime_error("Only READY invasions may be enabled");
    }
    document_=document;rules_=std::move(rules);enabled_=document.at("enabled").get<bool>();
    firstCheck_=first;globalCooldown_=cooldown;pity_=pity;maxChance_=cap;maxEvents_=max;maxPerDay_=perDay;
    status_=enabled_ ? "Waiting for eligible daytime gameplay" : "Invasions disabled";
}
const EventDirector::Rule& EventDirector::RuleFor(int loop,int day) const {
    const Rule* best=nullptr;
    for(const auto& rule:rules_)if(rule.day==day && rule.loop<=loop && (!best || rule.loop>best->loop))best=&rule;
    if(!best)throw std::runtime_error("No event schedule for this day");
    return *best;
}
double EventDirector::Random() { return std::generate_canonical<double,53>(random_); }
double EventDirector::Interval(const Rule& r) { return r.min+(r.max-r.min)*Random(); }
void EventDirector::Message(const std::string& text) {status_=text;messages_.push_back(text);dirty_=true;}
void EventDirector::Tick(double seconds,const Context& c) {
    if(!std::isfinite(seconds) || seconds<0)throw std::runtime_error("Invalid event time step");
    if(!c.available)return; // loading/unreadable flags are not an expedition exit
    if(!c.expedition) { if(open_)EndExpedition(); return; }
    if(!enabled_ || !c.permitted) {
        if(!active_.empty())Finish(false,"authority/gameplay permission lost");
        status_=enabled_ ? "Waiting for verified solo gameplay" : "Invasions disabled";return;
    }
    if(!open_) {
        open_=true;elapsed_=0;checks_=started_=completed_=misses_=0;
        perDay_.clear();occurrences_.clear();lastStarted_.clear();cooldown_=0;
        day_=c.day;loop_=c.loop;
        remaining_=std::max(firstCheck_,Interval(RuleFor(loop_,day_)));
        Message("Invasion checks started with independent runtime randomness");
    }
    if(!c.daytime) { if(!active_.empty())Finish(false,"daytime ended");return; }
    if(c.day<1 || c.day>2 || c.loop<1)throw std::runtime_error("Invalid event progression");
    if(day_!=c.day || loop_!=c.loop) {
        day_=c.day;loop_=c.loop;
        remaining_=std::min(remaining_,Interval(RuleFor(loop_,day_)));
        dirty_=true;
    }
    elapsed_+=seconds;cooldown_=std::max(0.,cooldown_-seconds);
    if(!active_.empty()) {
        activeElapsed_+=seconds;
        const auto& entries=document_.at("entries");
        const auto e=std::find_if(entries.begin(),entries.end(),[&](const auto& v){return v.at("id")==active_;});
        if(e==entries.end() || activeElapsed_>=e->at("timeout_s").get<double>())Finish(false,"invasion time limit reached");
        return;
    }
    remaining_=std::max(0.,remaining_-seconds);
    if(c.blocked) {status_="Event check deferred: native event, boss, or unsafe location";return;}
    if(started_>=maxEvents_ || perDay_[day_]>=maxPerDay_) {status_="Invasion limit reached";return;}
    if(cooldown_>0 || remaining_>0)return;
    std::vector<const nlohmann::json*> pool;
    double weight=0;
    for(const auto& e:document_.at("entries")) {
        const auto id=e.at("id").get<std::string>();
        const auto& days=e.at("days");
        if(!e.at("enabled").get<bool>() || e.at("status")!="READY" || !c.eligible.contains(id) ||
           loop_<e.at("min_loop").get<int>() || (e.at("max_loop").get<int>() && loop_>e.at("max_loop").get<int>()) ||
           std::find(days.begin(),days.end(),day_)==days.end() || occurrences_[id]>=e.at("max_per_expedition").get<int>() ||
           (lastStarted_.contains(id) && elapsed_-lastStarted_[id]<e.at("cooldown_s").get<double>()))continue;
        pool.push_back(&e);weight+=e.at("weight").get<double>();
    }
    if(pool.empty()) { status_="No eligible enabled invasion; no chance roll consumed";return; }
    const auto& rule=RuleFor(loop_,day_);
    const double chance=std::min(maxChance_,rule.chance+misses_*pity_),roll=Random();
    ++checks_;remaining_=Interval(rule);dirty_=true;
    lastCheck_={{"check",checks_},{"day",day_},{"loop",loop_},{"elapsed_s",elapsed_},{"chance",chance},{"roll",roll},{"selected",nullptr}};
    if(roll>=chance) {++misses_;Message(std::format("Event check {}: no invasion",checks_));return;}
    double pick=Random()*weight;
    const nlohmann::json* selected=pool.back();
    for(const auto* e:pool) {pick-=e->at("weight").get<double>();if(pick<0){selected=e;break;}}
    active_=selected->at("id").get<std::string>();activeElapsed_=0;misses_=0;
    ++started_;++perDay_[day_];++occurrences_[active_];lastStarted_[active_]=elapsed_;
    request_=Request{active_,++serial_};lastCheck_["selected"]=active_;
    Message("Selected invasion: "+selected->at("name").get<std::string>());
}
void EventDirector::Finish(bool cleared,const std::string& reason) {
    if(active_.empty())return;
    const auto id=std::exchange(active_,{});request_.reset();activeElapsed_=0;
    if(cleared)++completed_;
    cooldown_=globalCooldown_;
    Message(id+(cleared ? " cleared: " : " interrupted: ")+reason);
}
void EventDirector::EndExpedition() {
    Finish(false,"expedition ended");open_=false;request_.reset();dirty_=true;status_="Waiting for next expedition";
}
void EventDirector::CheckSoon() {remaining_=0;dirty_=true;}
std::optional<EventDirector::Request> EventDirector::TakeRequest() {return std::exchange(request_,std::nullopt);}
std::vector<std::string> EventDirector::TakeMessages() {return std::exchange(messages_,{});}
nlohmann::json EventDirector::Save() const {
    std::ostringstream random;random<<random_;
    nlohmann::json days=nlohmann::json::object();for(const auto& [d,n]:perDay_)days[std::to_string(d)]=n;
    return {{"schema",1},{"rng",random.str()},{"open",open_},{"elapsed_s",elapsed_},{"remaining_s",remaining_},
            {"cooldown_s",cooldown_},{"checks",checks_},{"started",started_},{"completed",completed_},{"misses",misses_},
            {"day",day_},{"loop",loop_},{"serial",serial_},{"per_day",days},{"occurrences",occurrences_},
            {"last_started",lastStarted_},{"active",active_},{"last_check",lastCheck_}};
}
void EventDirector::Load(const nlohmann::json& s) {
    if(s.at("schema")!=1)throw std::runtime_error("Unsupported invasion state");
    std::istringstream random(s.at("rng").get<std::string>());
    std::mt19937_64 restored;if(!(random>>restored))throw std::runtime_error("Invalid invasion random state");
    const double elapsed=Number(s,"elapsed_s",0,1e12),remaining=Number(s,"remaining_s",0,86400),cooldown=Number(s,"cooldown_s",0,86400);
    random_=restored;elapsed_=elapsed;remaining_=remaining;cooldown_=cooldown;
    open_=s.at("open").get<bool>();checks_=Integer(s,"checks",0,1000000000);
    started_=Integer(s,"started",0,1000000000);completed_=Integer(s,"completed",0,started_);misses_=Integer(s,"misses",0,1000000000);
    day_=Integer(s,"day",1,2);loop_=Integer(s,"loop",1,100000);serial_=s.at("serial").get<uint64_t>();
    perDay_.clear();for(const auto& [day,n]:s.at("per_day").items())perDay_[std::stoi(day)]=n.get<int>();
    occurrences_=s.at("occurrences").get<std::map<std::string,int>>();
    lastStarted_=s.at("last_started").get<std::map<std::string,double>>();lastCheck_=s.at("last_check");
    active_=s.at("active").get<std::string>();
    if(!active_.empty())Finish(false,"process restarted; consumed event is not replayed or rewarded");
}
}
