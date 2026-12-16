import AppKit
import Foundation
import Security
import Darwin

// This helper never exports a credential. Both the network destination and the
// vocabulary coming from the local application are fixed here.
private let svc="local.ordosfile.nexus.intake.cloud.verified"
private let fixedHost="api.openai-next.com"
private let base="https://"+fixedHost+"/v1/"
private let args=CommandLine.arguments
private let query:[String:Any]=[kSecClass as String:kSecClassGenericPassword,
   kSecAttrService as String:svc,kSecAttrAccount as String:"nexus-intake",
   kSecAttrSynchronizable as String:false]
private let gui=args.count==1 || args[1]=="configure"
func tell(_ title:String,_ details:String){
    let a=NSAlert();a.messageText=title;a.informativeText=details
    a.addButton(withTitle:"好");a.runModal()
}
func abortRun(_ label:String)->Never {
    if gui {
        let msg:[String:String]=[
          "HTTP_401":"网关未接受这枚密钥。请核对令牌及其启用状态。",
          "HTTP_403":"这枚密钥无权调用所选服务，请核对模型组和访问范围。",
          "HTTP_429":"网关暂时限制请求，请稍后再试。",
          "HTTP_402":"此次请求未通过网关的额度检查。",
          "INPUT_FORMAT":"密钥格式有误。",
          "NO_MODELS":"未找到已支持的通义或 DeepSeek 对话模型。",
          "NO_ANSWER":"测试返回的内容未通过核对。",
          "NOT_STORED":"本机钥匙串没有接受保存请求。"
        ]
        tell("云端分析未启用",(msg[label] ?? "可稍后重试。")+"  本次设置未保存。"+String(label.prefix(30)))
    }else{print(label)}
    exit(2)
}
private var pendingKey:String?=nil
private func activeModel()->String? {
    var q=query
    q[kSecReturnAttributes as String]=true
    q[kSecMatchLimit as String]=kSecMatchLimitOne
    var v:CFTypeRef?
    guard SecItemCopyMatching(q as CFDictionary,&v)==errSecSuccess,let attributes=v as? [String:Any],
        let raw=attributes[kSecAttrGeneric as String] as? Data,let id=String(data:raw,encoding:.utf8),allowed(id) else{return nil}
    return id
}
private func auth()->String {
    if let k=pendingKey{return k}
    let (c,d)=load(true)
    guard c==errSecSuccess,let d=d,let k=String(data:d,encoding:.utf8) else{abortRun("KEY_UNAVAILABLE")}
    return k
}
func load(_ reveal:Bool)->(OSStatus,Data?) {
    var q=query
    q[reveal ? kSecReturnData as String:kSecReturnAttributes as String]=true
    q[kSecMatchLimit as String]=kSecMatchLimitOne
    var v:CFTypeRef?
    let c=SecItemCopyMatching(q as CFDictionary,&v)
    return (c,v as? Data)
}
func matches(_ s:String,_ pat:String)->Bool { s.range(of:pat,options:.regularExpression) != nil }
func allowed(_ s:String)->Bool {
    let lower=s.lowercased()
    return s.count <= 80 && matches(lower,#"^(?:(?:qwen|deepseek|moonshotai|minimax|zai|openai|alibaba|tencent|baidu|zhipuai)/)?(?:qwen|deepseek|glm-|kimi-|gpt-|mini[mM]ax-|doubao-|hunyuan-|ernie-)[a-z0-9._:/-]{1,64}\z"#)
     && !lower.contains("..") && !lower.contains("//") && !lower.contains("sk-")
}
final class Gatekeeper:NSObject,URLSessionTaskDelegate,@unchecked Sendable {
    func urlSession(_ session:URLSession,task:URLSessionTask,willPerformHTTPRedirection response:HTTPURLResponse,
                    newRequest request:URLRequest,completionHandler:@escaping (URLRequest?)->Void){completionHandler(nil)}
}
final class ResultBox:@unchecked Sendable{
    var bytes=Data()
    var status=0
}
func remote(_ payload:Data?) -> [String:Any] {
    let k=auth()
    let url=URL(string:base+(payload == nil ? "models":"chat/completions"))!
    var req=URLRequest(url:url,cachePolicy:.reloadIgnoringLocalCacheData,timeoutInterval:12)
    req.httpMethod=payload == nil ? "GET":"POST"
    req.setValue("application/json",forHTTPHeaderField:"Accept")
    req.setValue("Bearer "+k,forHTTPHeaderField:"Authorization")
    if let payload=payload {
        req.setValue("application/json",forHTTPHeaderField:"Content-Type")
        req.httpBody=payload
    }
    let conf=URLSessionConfiguration.ephemeral
    conf.httpShouldSetCookies=false
    conf.httpCookieStorage=nil
    conf.urlCache=nil
    conf.urlCredentialStorage=nil
    conf.timeoutIntervalForResource=14
    let s=URLSession(configuration:conf,delegate:Gatekeeper(),delegateQueue:nil)
    let sem=DispatchSemaphore(value:0),b=ResultBox()
    let task=s.dataTask(with:req){ data,r,e in
        defer{sem.signal()}
        if e==nil, let http=r as? HTTPURLResponse, http.url==url,let data=data,data.count <= 2_000_000{
            b.bytes=data
            b.status=http.statusCode
        }
    }
    task.resume()
    guard sem.wait(timeout:.now()+16) == .success else{s.invalidateAndCancel();abortRun("TIMEOUT")}
    s.finishTasksAndInvalidate()
    guard b.status==200 else {abortRun("HTTP_"+String(b.status))}
    guard let doc=(try? JSONSerialization.jsonObject(with:b.bytes)) as? [String:Any],doc["error"]==nil else{abortRun("NO_DATA")}
    return doc
}
private func encode(_ obj:Any)->Data {
    guard let raw=try? JSONSerialization.data(withJSONObject:obj,options:[.sortedKeys,.withoutEscapingSlashes]) else{abortRun("BAD_OBJECT")}
    return raw
}
private let cmd=args.count>=2 ? args[1]:""
if cmd=="status" {print(activeModel() ?? "OFF");exit(0)}
private var chosen=""
private var input=Data()
private let enrolling=cmd=="enroll" || gui
func acceptCandidate(_ raw:String) {
    guard matches(raw,#"^sk-[A-Za-z0-9._-]{20,290}\z"#) else{abortRun("INPUT_FORMAT")}
    pendingKey=raw
}
if gui{
    let app=NSApplication.shared
    app.setActivationPolicy(.accessory)
    let a=NSAlert()
    a.messageText="脉络 · 飞书收件分析"
    a.informativeText="仅连接 api.openai-next.com。先读取可用模型，再用一份虚构案例试算，可能消耗接口额度。验证通过后保存在此 Mac 的登录钥匙串。\n\n飞书材料在本机提取类型和核对线索。云端只收到预设的分类、证据位置及匹配状态，不接收原件、消息原文或业务编号。"+(activeModel().map{"\n\n当前启用 "+$0} ?? "")
    let secure=NSSecureTextField(frame:NSRect(x:0,y:0,width:380,height:30))
    secure.placeholderString="粘贴新密钥"
    secure.setAccessibilityLabel("API 密钥")
    a.accessoryView=secure
    a.window.initialFirstResponder=secure
    a.addButton(withTitle:"验证并启用")
    a.addButton(withTitle:"取消")
    if activeModel() != nil {a.addButton(withTitle:"切回本机")}
    app.activate(ignoringOtherApps:true)
    let action=a.runModal()
    if action == .alertThirdButtonReturn && activeModel() != nil {
        let status=SecItemUpdate(query as CFDictionary,[kSecAttrGeneric as String:Data()] as CFDictionary)
        if status != errSecSuccess {abortRun("NOT_STORED")}
        tell("已切回本机","新收件将使用本机分析，已保存的凭据仍在本机钥匙串。")
        exit(0)
    }
    guard action == .alertFirstButtonReturn else {exit(0)}
    let raw=secure.stringValue.trimmingCharacters(in:.whitespacesAndNewlines)
    secure.stringValue=""
    acceptCandidate(raw)
}else if cmd=="enroll"{
    guard isatty(STDIN_FILENO)==1 else{abortRun("NO_TTY")}
    var prior=termios()
    guard tcgetattr(STDIN_FILENO,&prior)==0 else{abortRun("NO_TTY")}
    var t=prior
    t.c_lflag &= ~tcflag_t(ECHO)
    guard tcsetattr(STDIN_FILENO,TCSANOW,&t)==0 else{abortRun("NO_TTY")}
    print("SECURE_INPUT_READY");fflush(stdout)
    let raw=readLine()
    _=tcsetattr(STDIN_FILENO,TCSANOW,&prior)
    acceptCandidate(raw ?? "")
}
if enrolling{
    guard let rows=remote(nil)["data"] as? [[String:Any]] else{abortRun("NO_MODELS")}
    let ids=rows.compactMap{$0["id"] as? String}.filter{allowed($0)}
    let order=["qwen3.5-flash","qwen3.5-plus","qwen-plus","qwen-flash","qwen3-30b-a3b-instruct-2507","qwen3-235b-a22b-instruct-2507","qwen-turbo","deepseek-chat","deepseek-v3.2","deepseek-v3.1","deepseek-v3","deepseek-v4-flash","glm-4.5-air","glm-4-flash"]
    for candidate in order {
        if let id=ids.first(where:{$0.lowercased()==candidate || $0.lowercased().hasSuffix("/"+candidate)}) {chosen=id;break}
    }
    if chosen.isEmpty {abortRun("NO_MODELS")}
    input=Data(#"{"rows":[{"src":"file","kinds":["contract"],"linked":true,"batch":false}],"material":"invoice","conflict":false,"multiple":false,"mismatch":false,"diff":true,"duplicate":false}"#.utf8)
}else if cmd=="analyze",args.count==3,allowed(args[2]),let model=activeModel(),model==args[2] {
    chosen=model
    input=FileHandle.standardInput.readDataToEndOfFile()
}else{abortRun("BAD_MODE")}
guard input.count<=6000, let data=try? JSONDecoder().decode(Features.self,from:input), (1...20).contains(data.rows.count) else {abortRun("NO_SIGNALS")}
let prompts="""
你是农牧企业单据审阅员。输入是已脱敏的结构化线索，没有原件、单位、金额或客户信息。每行按从1开始的顺序编号，src为原件、OCR、私聊转发、追加说明。kinds表明可核实的合同编号、发票号码、交付批次或客户线索。linked为该行可定位唯一已授权项目，batch为存在批次。结合整份材料与匹配状况，选择最适合复核归属的一行。优先已关联的合同编号，其次是含客户和交付批次的说明、票号、客户。kind必须属于选中行的kinds。focus为下一个复核动作，只取 review（冲突、缺少依据）、version（发票匹配但有关联版本差）、amount（开票金额不一致）、duplicate（已存同件）、delivery（应核对交付批次）、invoice（应检查票据）、project（应核对项目）。多处冲突时人工复核。不给出审批、收款、付款、签收或归档决定。输出单个JSON对象，只含line整数、kind枚举、focus枚举。无可靠依据时line为0、kind为none、focus为review。
"""
guard data.rows.allSatisfy({(1...4).contains($0.kinds.count)}),
      let safe=try? JSONEncoder().encode(data),let sanitized=String(data:safe,encoding:.utf8) else{abortRun("NO_SIGNALS")}
var body:[String:Any]=["model":chosen,"messages":[["role":"system","content":prompts],["role":"user","content":sanitized]],"stream":false,"max_tokens":380]
if chosen.lowercased().contains("qwen"){body["enable_thinking"]=false}
let ret=remote(encode(body))
guard let choices=ret["choices"] as? [[String:Any]],choices.count==1,let ch=choices.first,ch["finish_reason"] as? String=="stop",
let m=ch["message"] as? [String:Any],m["role"] as? String=="assistant",m["tool_calls"]==nil,
let text=m["content"] as? String,text.utf8.count<=1400 else{abortRun("NO_ANSWER")}
var txt=text.trimmingCharacters(in:.whitespacesAndNewlines)
if txt.hasPrefix("```json") && txt.hasSuffix("```"){txt=String(txt.dropFirst(7).dropLast(3)).trimmingCharacters(in:.whitespacesAndNewlines)}
guard txt.utf8.count<230,matches(txt,#"^\{[\sA-Za-z0-9\",:]+\}\z"#),let _=try? JSONDecoder().decode(Answer.self,from:Data(txt.utf8)) else{abortRun("BAD_ANSWER")}
if enrolling{
    guard let checked=try? JSONDecoder().decode(Answer.self,from:Data(txt.utf8)),checked.line==1,checked.kind == .contract,checked.focus == .version,let k=pendingKey else{abortRun("BAD_ANSWER")}
    let fields:[String:Any]=[kSecAttrGeneric as String:Data(chosen.utf8),kSecValueData as String:Data(k.utf8)]
    var rc=SecItemUpdate(query as CFDictionary,fields as CFDictionary)
    if rc==errSecItemNotFound {
        var q=query.merging(fields){_,new in new}
        q[kSecAttrLabel as String]="脉络 · 飞书脱敏分析 · openai-next"
        q[kSecAttrAccessible as String]=kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        rc=SecItemAdd(q as CFDictionary,nil)
    }
    guard rc==errSecSuccess,activeModel()==chosen else{abortRun("NOT_STORED")}
    pendingKey=nil
    if gui {tell("已启用 "+chosen,"仅对原 Mac 的飞书联调生效，重新打开收件助手即可查看。")}
    else{print("ENABLED "+chosen)}
}else{print(txt)}
enum Source:String,Codable{case file,ocr,caption,note}
enum Kind:String,Codable{case contract,invoice,delivery,customer}
enum Material:String,Codable{case delivery,invoice,other}
enum Focus:String,Codable{case review,version,amount,duplicate,delivery,invoice,project}
struct Clue:Codable{let src:Source;let kinds:[Kind];let linked:Bool;let batch:Bool}
struct Features:Codable{let rows:[Clue];let material:Material;let conflict:Bool;let multiple:Bool;let mismatch:Bool;let diff:Bool;let duplicate:Bool}
struct Answer:Decodable{let line:Int;let kind:Kind;let focus:Focus}
