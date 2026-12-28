#include "poopreign/nightlord_preview.hpp"
#include <algorithm>
#include <cmath>
#include <format>
#include <utility>

namespace nbl::poopreign {
bool NightlordPreview::Family::Cleared() const {
    for(const auto& [memberId,count]:requiredCounts)
        if(std::count_if(seen.begin(),seen.end(),[&](const auto& v){return v.second.id==memberId;})<count)return false;
    return requested && !pending && !seen.empty() && std::all_of(seen.begin(),seen.end(),[](const auto& v){return v.second.hp<=0;});
}
bool NightlordPreview::Cleared(int s) const {
    if(s<0 || size_t(s)>=segments_.size() || !segments_[size_t(s)].released)return false;
    const auto& ids=segments_[size_t(s)].families;
    return !ids.empty() && std::all_of(ids.begin(),ids.end(),[&](size_t f){return families_[f].Cleared();});
}
const NightlordPreview::Family* NightlordPreview::Parent(const nlohmann::json& gate) const {
    const int s=gate.at("segment").get<int>();
    int ordinal=gate.value("instance",0);
    for(size_t f:segments_.at(size_t(s)).families)
        if(families_[f].id==gate.at("actor").get<std::string>() && ordinal--==0)return &families_[f];
    return nullptr;
}
bool NightlordPreview::Ready(const nlohmann::json& gate) const {
    const auto kind=gate.at("kind").get<std::string>();
    if(kind=="start")return true;
    if(kind=="initial_delay")return segments_.front().clock>=gate.at("delay_s").get<float>();
    if(kind=="cleared")return std::all_of(gate.at("segments").begin(),gate.at("segments").end(),[&](const auto& s){return Cleared(s.template get<int>());});
    const auto& source=segments_.at(gate.at("segment").get<size_t>());
    if(!source.released)return false;
    if(kind=="released")return true;
    if(kind=="delay")return source.clock>=gate.at("delay_s").get<float>();
    const auto* parent=Parent(gate);
    if(!parent)return false;
    if(kind=="death")return parent->Cleared();
    if(kind=="health_below") {
        if(parent->Cleared())return true;
        for(const auto& [key,b]:parent->seen) {
            (void)key;
            if(b.id==gate.at("actor").get<std::string>() && b.maxHp>0 && float(b.hp)<=float(b.maxHp)*gate.at("fraction").get<float>())return true;
        }
    }
    return false;
}
bool NightlordPreview::Start(const nlohmann::json& graph,const std::array<float,3>& at,std::string* error,const std::string& encounterKind) {
    Stop();
    label_=encounterKind=="invasion" ? "Invasion" : "Nightlord test";
    try {
        if((encounterKind!="nightlord_lab" && encounterKind!="invasion") ||
           !graph.at("design").get<std::string>().starts_with(encounterKind=="invasion" ? "invasion." : "custom.nightlord.") ||
           graph.at("segments").empty() || graph.at("rounds").empty())throw std::runtime_error("invalid encounter graph/namespace");
        graph_=graph;at_=at;tag_=std::format("{}#{}",encounterKind,++serial_);
        for(const auto& s:graph_.at("segments")) {
            const size_t index=segments_.size();
            if(s.at("index").get<size_t>()!=index)throw std::runtime_error("nonconsecutive segment indices");
            const auto& gate=s.at("gate");
            const auto kind=gate.at("kind").get<std::string>();
            if(kind!="start" && kind!="initial_delay" && kind!="cleared" && kind!="released" && kind!="delay" && kind!="death" && kind!="health_below")throw std::runtime_error("unsupported test gate");
            if(gate.contains("segment") && gate.at("segment").get<size_t>()>=index)throw std::runtime_error("test gate references a future segment");
            if(gate.contains("delay_s") && (!gate.at("delay_s").is_number() || !std::isfinite(gate.at("delay_s").get<float>()) || gate.at("delay_s").get<float>()<0))throw std::runtime_error("invalid test delay");
            if(gate.contains("fraction") && (!gate.at("fraction").is_number() || !std::isfinite(gate.at("fraction").get<float>()) || gate.at("fraction").get<float>()<=0 || gate.at("fraction").get<float>()>1))throw std::runtime_error("invalid health trigger");
            for(const auto& prior:gate.value("segments",nlohmann::json::array()))if(prior.get<size_t>()>=index)throw std::runtime_error("test clear gate references a future segment");
            Segment segment;
            if(s.contains("delay_s") && (!s.at("delay_s").is_number() || !std::isfinite(s.at("delay_s").get<float>()) || s.at("delay_s").get<float>()<0))throw std::runtime_error("invalid wave delay");
            for(const auto& a:s.at("actors")) {
                const int count=a.at("count").get<int>();
                if(count<1 || count>128 || a.at("id").get<std::string>().empty())throw std::runtime_error("invalid test actor quantity/identity");
                const auto offset=a.value("offset",std::vector<float>{0,0});
                if(offset.size()!=2 || !std::isfinite(offset[0]) || !std::isfinite(offset[1]))throw std::runtime_error("invalid test actor offset");
                for(int n=0;n<count;++n) {
                    Family f;
                    f.id=a.at("id").get<std::string>();f.segment=int(index);f.ordinal=n;
                    if(graph_.contains("required_members") && graph_["required_members"].contains(f.id))
                        f.requiredMembers=graph_["required_members"][f.id].get<std::vector<std::string>>();
                    if(encounterKind=="invasion") {
                        f.requiredCounts=graph_.at("required_member_counts").at(f.id).get<std::map<std::string,int>>();
                        if(!f.requiredCounts.contains(f.id) || f.requiredCounts.at(f.id)!=1)throw std::runtime_error("missing invasion root contract");
                        for(const auto& [id,quantity]:f.requiredCounts)if(id.empty() || quantity<1 || quantity>128)throw std::runtime_error("invalid required member count");
                    }
                    f.group=std::format("{}.s{}.a{}",tag_,index,segment.families.size());
                    segment.families.push_back(families_.size());families_.push_back(std::move(f));
                }
            }
            if(segment.families.empty())throw std::runtime_error("empty test segment");
            if(s.contains("positions")) {
                if(encounterKind!="invasion" || s.at("positions").size()!=segment.families.size())throw std::runtime_error("invalid invasion placement count");
                for(const auto& position:s.at("positions")) {
                    const auto p=position.get<std::vector<float>>();
                    if(p.size()!=3 || std::any_of(p.begin(),p.end(),[](float v){return !std::isfinite(v);}))throw std::runtime_error("invalid invasion placement");
                }
            }
            segments_.push_back(std::move(segment));
        }
        std::vector<int> memberships(segments_.size(),0);
        for(const auto& round:graph_.at("rounds")) {
            if(!round.at("name").is_string() || round.at("segments").empty())throw std::runtime_error("invalid test health-bar round");
            for(const auto& s:round.at("segments")) {
                const size_t index=s.get<size_t>();
                if(index>=segments_.size() || ++memberships[index]!=1)throw std::runtime_error("invalid/duplicate health-bar membership");
            }
        }
        if(std::any_of(memberships.begin(),memberships.end(),[](int n){return n!=1;}))throw std::runtime_error("test segment has no health-bar round");
        running_=true;status_="Testing "+graph.at("name").get<std::string>();return true;
    } catch(const std::exception& e) {
        status_=label_+" blocked: "+e.what();running_=false;
        if(error)*error=status_;
        return false;
    }
}
void NightlordPreview::Tick(float dt,const std::vector<Body>& bodies) {
    if(!running_)return;
    for(auto& f:families_) {
        f.pending=false;
        for(const auto& b:bodies)if(b.group==f.group) {
            // Controller summons and nonobjective helpers retain their combat
            // behavior, but cannot inflate the boss gauge or block its death.
            if(!f.requiredMembers.empty() && std::find(f.requiredMembers.begin(),f.requiredMembers.end(),b.id)==f.requiredMembers.end())continue;
            f.pending=f.pending || b.pending;
            // Only a positive sample establishes a live instance. Missing or
            // unloaded bodies retain their last known HP and cannot win a test.
            if(b.key && ((!b.pending && b.hp>0) || f.seen.contains(b.key)))f.seen[b.key]=b;
        }
        if(f.requested && !f.pending && f.seen.empty() && (f.waiting+=dt)>90) {Fail(f.group,"spawn was never observed");return;}
        if(!f.retired && f.Cleared()) {f.retired=true;retirements_.push_back(f.group);}
    }
    for(size_t n=0;n<segments_.size();++n) {
        auto& segment=segments_[n];
        if(segment.released || n==0)segment.clock+=dt;
        if(segment.released || !Ready(graph_.at("segments").at(n).at("gate")))continue;
        segment.readyFor+=dt;
        if(segment.readyFor<graph_.at("segments").at(n).value("delay_s",0.f))continue;
        segment.released=true;segment.clock=0;
        const auto& spec=graph_.at("segments").at(n);
        auto centre=at_;
        if(spec.at("gate").value("kind",std::string())=="death")
            if(const auto* p=Parent(spec.at("gate"));p && !p->seen.empty())centre=p->seen.rbegin()->second.at;
        size_t index=0;
        for(const auto& a:spec.at("actors"))for(int k=0;k<a.at("count").get<int>();++k,++index) {
            auto& f=families_[segment.families[index]];
            auto pos=Director::Place(centre,int(index),3.5f);
            const auto offset=a.value("offset",std::vector<float>{0,0});
            pos[0]+=offset[0];pos[2]+=offset[1];
            if(spec.contains("positions"))pos=spec.at("positions").at(index).get<std::array<float,3>>();
            f.requested=true;spawns_.push_back({f.id,pos,f.group});
        }
    }
    if(std::all_of(segments_.begin(),segments_.end(),[&](const Segment& s){return s.released && std::all_of(s.families.begin(),s.families.end(),[&](size_t f){return families_[f].Cleared();});})) {
        running_=false;completed_=true;status_=label_+" cleared (no expedition rewards or flags)";
    }
}
std::optional<NightlordPreview::Bar> NightlordPreview::CurrentBar() const {
    if(!running_)return std::nullopt;
    for(const auto& round:graph_.at("rounds")) {
        bool active=false;
        Bar bar{round.at("name").get<std::string>(),0,0};
        std::vector<size_t> roundFamilies;
        for(const auto& s:round.at("segments"))for(size_t f:segments_.at(s.get<size_t>()).families)roundFamilies.push_back(f);
        std::optional<nlohmann::json> sourcePhase;
        if(roundFamilies.size()==1 && graph_.contains("source_phases")) {
            const auto& family=families_[roundFamilies[0]];
            if(graph_.at("source_phases").contains(family.id))
                for(const auto& phase:graph_.at("source_phases").at(family.id))
                    for(const auto& [key,b]:family.seen) {
                        (void)key;
                        if(b.hp>0 && b.id==phase.at("id").get<std::string>())sourcePhase=phase;
                    }
            if(sourcePhase)bar.name=sourcePhase->at("name").get<std::string>();
        }
        for(const auto& segment:round.at("segments")) {
            const auto& s=segments_.at(segment.get<size_t>());
            if(!s.released)continue;
            // Keep a current-wave bar visible while the rest of its batch
            // arrives. Unobserved/future bodies never contribute phantom HP.
            for(size_t id:s.families) {
                const auto& f=families_[id];
                active=active || !f.Cleared();
                for(const auto& [key,b]:f.seen) {
                    (void)key;
                    if(sourcePhase && std::none_of(sourcePhase->at("members").begin(),sourcePhase->at("members").end(),[&](const auto& id){return id.template get<std::string>()==b.id;}))continue;
                    bar.hp+=std::max(0,b.hp);bar.maxHp+=std::max(0,b.maxHp);
                }
            }
        }
        if(active && bar.maxHp>0)return bar;
    }
    return std::nullopt;
}
bool NightlordPreview::Assembling(const std::string& group) const {
    if(!running_)return false;
    for(const auto& f:families_)if(f.group==group) {
        const auto round=graph_.at("segments").at(size_t(f.segment)).at("round");
        return std::any_of(families_.begin(),families_.end(),[&](const Family& other){return other.requested && other.seen.empty() && graph_.at("segments").at(size_t(other.segment)).at("round")==round;});
    }
    return false;
}
bool NightlordPreview::Assembling() const {
    return running_ && std::any_of(families_.begin(),families_.end(),[](const Family& family){return family.requested && family.seen.empty();});
}
void NightlordPreview::Fail(const std::string& group,const std::string& reason) {
    if(group==tag_ || group.starts_with(tag_+".")) {running_=false;completed_=false;spawns_.clear();status_=label_+" failed: "+reason;}
}
void NightlordPreview::Stop() {running_=false;completed_=false;spawns_.clear();retirements_.clear();families_.clear();segments_.clear();graph_=nlohmann::json();status_="No encounter running";}
void NightlordPreview::Recenter(float dx,float dz) {
    at_[0]+=dx;at_[2]+=dz;
    for(auto& f:families_)for(auto& [key,b]:f.seen){(void)key;b.at[0]+=dx;b.at[2]+=dz;}
    for(auto& s:spawns_){s.at[0]+=dx;s.at[2]+=dz;}
    if(graph_.is_object())for(auto& segment:graph_.at("segments"))if(segment.contains("positions"))
        for(auto& p:segment["positions"]){p[0]=p[0].get<float>()+dx;p[2]=p[2].get<float>()+dz;}
}
std::vector<SpawnOrder> NightlordPreview::TakeSpawns() {return std::exchange(spawns_,{});}
std::vector<std::string> NightlordPreview::TakeRetirements() {return std::exchange(retirements_,{});}
}
